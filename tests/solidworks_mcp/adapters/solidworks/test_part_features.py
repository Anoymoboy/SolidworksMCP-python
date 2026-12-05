"""Shell, draft and rib (``part_features``), pure and over fake COM.

The fakes follow the 2026-12-04 probe (com-api-pitfalls #58): shell and rib
return nothing, draft returns the feature, the new feature is the last in
the tree, and the volume change is what proves a feature did something.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

from solidworks_mcp.adapters.base import AdapterResult, AdapterResultStatus
from solidworks_mcp.adapters.solidworks import face_selection as fs
from solidworks_mcp.adapters.solidworks import features, io
from solidworks_mcp.adapters.solidworks import part_features as pf

# ---- pure helpers ------------------------------------------------------------------


def test_positive_and_points() -> None:
    assert pf.positive(2, "t") == 2.0
    for bad in (0, -1, True, "2", float("inf")):
        with pytest.raises(ValueError, match="t must be a positive number"):
            pf.positive(bad, "t")
    assert pf.is_point([1, 2, 3]) and not pf.is_point([1, 2]) and not pf.is_point("x")
    assert not pf.is_point([True, 0, 0])


def test_face_items() -> None:
    assert pf.face_items([" pr1:a ", [1, 2, 3]], "faces") == ["pr1:a", [1.0, 2.0, 3.0]]
    assert pf.face_items(None, "faces", allow_empty=True) == []
    assert pf.face_items([], "faces", allow_empty=True) == []
    for bad in (None, [], "pr1:a"):
        with pytest.raises(ValueError, match="faces must be a non-empty list"):
            pf.face_items(bad, "faces")
    with pytest.raises(ValueError, match="Face 5 in faces is neither"):
        pf.face_items([5], "faces")


def test_neutral_reference_angle_and_direction() -> None:
    assert pf.neutral_reference([0, 0, 0]) == ("face", [0.0, 0.0, 0.0])
    assert pf.neutral_reference(" pr1:abc ") == ("face", "pr1:abc")
    assert pf.neutral_reference("mock:5") == ("face", "mock:5")
    assert pf.neutral_reference("Top Plane") == ("plane", "Top Plane")
    for bad in ("", None, 3):
        with pytest.raises(ValueError, match="neutral must be a planar face"):
            pf.neutral_reference(bad)
    assert pf.normalize_draft_angle(5) == 5.0
    with pytest.raises(ValueError, match="below 90"):
        pf.normalize_draft_angle(90)
    assert pf.normalize_rib_direction(None) == "parallel"
    assert pf.normalize_rib_direction(" Normal ") == "normal"
    with pytest.raises(ValueError, match="'parallel' or 'normal'"):
        pf.normalize_rib_direction("up")


def test_shell_thickness_and_change() -> None:
    pf.check_shell_thickness(2.0, [50, 40, 30])
    pf.check_shell_thickness(2.0, None)
    with pytest.raises(ValueError, match="only 30.0 mm across"):
        pf.check_shell_thickness(15.0, [50, 40, 30])
    before = {"volume_mm3": 60000.0, "body_count": 1}
    assert pf.changed(before, {"volume_mm3": 13632.0, "body_count": 1})
    assert pf.changed(before, {"volume_mm3": 60000.0, "body_count": 2})
    assert not pf.changed(before, {"volume_mm3": 60000.0005, "body_count": 1})
    assert pf.changed(before, {"volume_mm3": None, "body_count": 1})
    assert not pf.changed({"volume_mm3": None}, {"volume_mm3": None})
    assert pf.change_payload(before, {"volume_mm3": 13632.0, "body_count": 1}) == {
        "volume_before_mm3": 60000.0,
        "volume_after_mm3": 13632.0,
        "volume_delta_mm3": -46368.0,
        "body_count_before": 1,
        "body_count_after": 1,
    }
    assert pf.change_payload({}, {})["volume_delta_mm3"] is None
    assert "Shell1 but it changed neither" in pf.no_change_message("Shell1", "Hint.")


# ---- COM helpers -------------------------------------------------------------------


class _Model:
    def __init__(self) -> None:
        self.calls: list[Any] = []
        self.SelectionManager = SimpleNamespace(
            CreateSelectData=lambda: SimpleNamespace(Mark=-1)
        )
        self.tree: list[Any] = []

    def ClearSelection2(self, all_: bool) -> None:  # noqa: N802
        self.calls.append("clear")

    def FeatureByPositionReverse(self, i: int) -> Any:  # noqa: N802
        return self.tree[-1] if self.tree else None

    def EditDelete(self) -> None:  # noqa: N802
        self.calls.append("delete")
        self.tree.pop()

    def EditRebuild3(self) -> None:  # noqa: N802
        self.calls.append("rebuild")


class _Adapter:
    def __init__(self) -> None:
        self.currentModel = _Model()

    def _attempt(self, fn: Any, default: Any = None) -> Any:
        try:
            return fn()
        except Exception:  # noqa: BLE001 - mirror the adapter
            return default


@pytest.fixture(autouse=True)
def _plain(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(io._sw_type_info, "flagged", lambda obj, name: obj)
    monkeypatch.setattr(
        "solidworks_mcp.adapters.solidworks.com_utils.flag", lambda *a: None
    )


def test_snapshot(monkeypatch: pytest.MonkeyPatch) -> None:
    adapter = _Adapter()
    monkeypatch.setattr(io, "_solid_bodies", lambda adapter, part: ["b"])
    monkeypatch.setattr(io, "_bodies_volume_mm3", lambda adapter, bodies: 60000.00004)
    monkeypatch.setattr(
        io, "_extreme_point_box", lambda adapter, b: {"size": [1, 2, 3]}
    )
    assert pf.snapshot(adapter) == {
        "volume_mm3": 60000.0,
        "body_count": 1,
        "box_size_mm": [1, 2, 3],
    }
    monkeypatch.setattr(io, "_solid_bodies", lambda adapter, part: None)
    monkeypatch.setattr(io, "_bodies_volume_mm3", lambda adapter, bodies: None)
    assert pf.snapshot(adapter) == {
        "volume_mm3": None,
        "body_count": None,
        "box_size_mm": None,
    }


def test_resolve_faces(monkeypatch: pytest.MonkeyPatch) -> None:
    class _Inspector:
        def __init__(self, adapter: Any) -> None:
            pass

        def resolve(self, face_id: str) -> str:
            return f"face {face_id}"

    class _Selector:
        def __init__(self, adapter: Any) -> None:
            pass

        def faces(self) -> list[str]:
            return ["listed"]

        def face_at_point(self, faces: list[str], point: list[float]) -> Any:
            if point == [9.0, 9.0, 9.0]:
                raise LookupError("off")
            return SimpleNamespace(handle=f"face at {point}")

    monkeypatch.setattr(fs, "FaceInspector", _Inspector)
    monkeypatch.setattr(fs, "FaceEdgeSelector", _Selector)
    assert pf.resolve_faces(_Adapter(), ["pr1:a", [0.0, 0.0, 0.0]]) == [
        "face pr1:a",
        "face at [0.0, 0.0, 0.0]",
    ]
    with pytest.raises(LookupError, match="not a face of the active part"):
        pf.resolve_faces(_Adapter(), [[9.0, 9.0, 9.0]])


class _Face:
    def __init__(self, ok: bool = True) -> None:
        self.ok = ok
        self.calls: list[tuple[bool, int]] = []

    def Select4(self, append: bool, data: Any) -> bool:  # noqa: N802
        self.calls.append((append, data.Mark))
        return self.ok


def test_select_entities() -> None:
    adapter = _Adapter()
    faces = [_Face(), _Face()]
    pf.select_entities(adapter, faces, 2, False)
    assert faces[0].calls == [(False, 2)] and faces[1].calls == [(True, 2)]
    with pytest.raises(RuntimeError, match="Entity 2 of 2 could not be selected"):
        pf.select_entities(adapter, [_Face(), _Face(ok=False)], 0, True)
    assert adapter.currentModel.calls == ["clear"]


class _Feature:
    def __init__(self, name: str, selects: bool = True) -> None:
        self.Name = name
        self.selects = selects

    def Select2(self, append: bool, mark: int) -> bool:  # noqa: N802
        return self.selects


def test_newest_and_delete() -> None:
    adapter = _Adapter()
    assert pf.newest_feature(adapter) == (None, None)
    feature = _Feature("Shell1")
    adapter.currentModel.tree.append(feature)
    assert pf.newest_feature(adapter) == (feature, "Shell1")
    pf.delete_feature(adapter, feature)
    assert adapter.currentModel.calls == ["clear", "delete", "rebuild"]
    stuck = _Feature("Draft1", selects=False)
    adapter.currentModel.tree.append(stuck)
    pf.delete_feature(adapter, stuck)
    assert adapter.currentModel.tree == [stuck]


def _counts(monkeypatch: pytest.MonkeyPatch, *values: int | None) -> None:
    seq = iter(values)
    monkeypatch.setattr(features, "_feature_count", lambda adapter: next(seq))


def _snapshots(monkeypatch: pytest.MonkeyPatch, *volumes: float) -> None:
    seq = iter(volumes)
    monkeypatch.setattr(
        pf,
        "snapshot",
        lambda adapter: {"volume_mm3": next(seq), "body_count": 1, "box_size_mm": None},
    )


def test_build_feature(monkeypatch: pytest.MonkeyPatch) -> None:
    adapter = _Adapter()
    seen: list[Any] = []

    def build(before: dict[str, Any]) -> None:
        seen.append(before["volume_mm3"])
        adapter.currentModel.tree.append(_Feature("Shell1"))

    _counts(monkeypatch, 19, 20)
    _snapshots(monkeypatch, 60000.0, 13632.0)
    built = pf.build_feature(adapter, build, "Hint.")
    assert built["name"] == "Shell1" and seen == [60000.0]
    assert built["change"]["volume_delta_mm3"] == -46368.0


def test_build_feature_failures(monkeypatch: pytest.MonkeyPatch) -> None:
    adapter = _Adapter()
    _counts(monkeypatch, 19, 19)
    _snapshots(monkeypatch, 60000.0)
    with pytest.raises(RuntimeError, match="did not build the feature. Hint."):
        pf.build_feature(adapter, lambda before: None, "Hint.")
    _counts(monkeypatch, None, 20)
    _snapshots(monkeypatch, 60000.0)
    with pytest.raises(RuntimeError, match="did not build"):
        pf.build_feature(adapter, lambda before: None, "Hint.")

    def build(before: dict[str, Any]) -> None:
        adapter.currentModel.tree.append(_Feature("Rib1"))

    _counts(monkeypatch, 19, 20)
    _snapshots(monkeypatch, 60000.0, 60000.0)
    with pytest.raises(RuntimeError, match="Rib1 but it changed neither"):
        pf.build_feature(adapter, build, "Hint.")
    assert "delete" in adapter.currentModel.calls
    adapter.currentModel.tree.clear()

    def nameless(before: dict[str, Any]) -> None:
        adapter.currentModel.tree.append(_Feature(""))

    _counts(monkeypatch, 19, 20)
    _snapshots(monkeypatch, 60000.0, 60000.0)
    with pytest.raises(RuntimeError, match="built the feature but"):
        pf.build_feature(adapter, nameless, "Hint.")


def test_select_plane(monkeypatch: pytest.MonkeyPatch) -> None:
    picked: list[tuple[str, int, bool]] = []

    def select(adapter: Any, name: str, mark: int, append: bool) -> bool:
        picked.append((name, mark, append))
        return name == "Top Plane"

    monkeypatch.setattr(features, "_select_named_feature", select)
    pf._select_plane(_Adapter(), "Top Plane", 1, False)
    with pytest.raises(LookupError, match="No reference plane named 'Nope'"):
        pf._select_plane(_Adapter(), "Nope", 1, False)
    assert picked[0] == ("Top Plane", 1, False)


# ---- the mixin ---------------------------------------------------------------------


class _Manager:
    def __init__(self) -> None:
        self.calls: list[tuple[str, tuple[Any, ...]]] = []

    def InsertMultiFaceDraft(self, *args: Any) -> Any:  # noqa: N802
        self.calls.append(("draft", args))
        return object()

    def InsertRib(self, *args: Any) -> None:  # noqa: N802
        self.calls.append(("rib", args))


class _MixinModel(_Model):
    def __init__(self) -> None:
        super().__init__()
        self.FeatureManager = _Manager()
        self.shells: list[tuple[float, bool]] = []

    def InsertFeatureShell(self, thickness: float, outward: bool) -> None:  # noqa: N802
        self.shells.append((thickness, outward))


class _Mixin(pf.SolidWorksPartFeaturesMixin):
    def __init__(self, doc: str = "part") -> None:
        self.currentModel = _MixinModel()
        self.doc = doc
        self._last_sketch_name: str | None = None

    def _attempt(self, fn: Any, default: Any = None) -> Any:
        try:
            return fn()
        except Exception:  # noqa: BLE001
            return default

    def _handle_com_operation(self, name: str, fn: Any) -> Any:
        try:
            return AdapterResult(status=AdapterResultStatus.SUCCESS, data=fn())
        except Exception as exc:  # noqa: BLE001 - mirror the adapter
            return AdapterResult(
                status=AdapterResultStatus.ERROR, error=f"Error in {name}: {exc}"
            )


@pytest.fixture
def _part(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    """A part whose features build, with recorded selections."""
    from solidworks_mcp.adapters.solidworks import simulation

    state: dict[str, Any] = {"selected": [], "box": [50, 40, 30], "volumes": None}

    def problem(adapter: Any, operation: str) -> Any:
        if adapter.doc != "part":
            return AdapterResult(status=AdapterResultStatus.ERROR, error="needs a part")
        return None

    monkeypatch.setattr(simulation, "_part_problem", problem)
    monkeypatch.setattr(pf, "resolve_faces", lambda adapter, items: list(items))
    monkeypatch.setattr(
        pf,
        "select_entities",
        lambda adapter, handles, mark, append: state["selected"].append(
            (list(handles), mark, append)
        ),
    )
    monkeypatch.setattr(
        pf,
        "_select_plane",
        lambda adapter, name, mark, append: state["selected"].append(
            (name, mark, append)
        ),
    )

    def build(adapter: Any, fn: Any, hint: str) -> dict[str, Any]:
        before = {"volume_mm3": 60000.0, "body_count": 1, "box_size_mm": state["box"]}
        fn(before)
        delta = state["volumes"] if state["volumes"] is not None else -1.0
        return {
            "name": "Feature1",
            "change": {"volume_delta_mm3": delta},
            "before": before,
        }

    monkeypatch.setattr(pf, "build_feature", build)
    return state


@pytest.mark.asyncio
async def test_add_shell(_part: dict[str, Any]) -> None:
    adapter = _Mixin()

    done = await adapter.add_shell([[0.0, 30.0, 0.0]], 2, outward=True)
    closed = await adapter.add_shell(None, 2)
    thick = await adapter.add_shell([], 15)
    bad = await adapter.add_shell([], 0)
    drawing = await _Mixin(doc="drawing").add_shell([], 2)

    assert done.data == {
        "name": "Feature1",
        "thickness_mm": 2.0,
        "outward": True,
        "faces_removed": 1,
        "change": {"volume_delta_mm3": -1.0},
    }
    assert adapter.currentModel.shells == [(0.002, True), (0.002, False)]
    assert _part["selected"] == [([[0.0, 30.0, 0.0]], 0, False)]
    assert closed.data["faces_removed"] == 0
    assert "leaves no hollow" in (thick.error or "")
    assert "positive number" in (bad.error or "")
    assert drawing.error == "needs a part"


@pytest.mark.asyncio
async def test_add_draft(_part: dict[str, Any]) -> None:
    adapter = _Mixin()
    _part["volumes"] = 2881.3

    widened = await adapter.add_draft(["pr1:s"], [0.0, 0.0, 0.0], 5)
    _part["volumes"] = -2718.0
    narrowed = await adapter.add_draft(["pr1:s"], "Top Plane", 5, reverse=True)
    same = await adapter.add_draft(["pr1:s"], "pr1:s", 5)
    bad = await adapter.add_draft(["pr1:s"], "Top Plane", 95)

    assert widened.data["material"] == "added"
    assert narrowed.data["material"] == "removed" and narrowed.data["reverse"] is True
    calls = adapter.currentModel.FeatureManager.calls
    assert calls[0][1][1:] == (False, False, 0, False, False)
    assert calls[1][1][1] is True
    assert _part["selected"][:2] == [
        ([[0.0, 0.0, 0.0]], 1, False),
        (["pr1:s"], 2, True),
    ]
    assert _part["selected"][2] == ("Top Plane", 1, False)
    assert "cannot also be a face to draft" in (same.error or "")
    assert "below 90" in (bad.error or "")


@pytest.mark.asyncio
async def test_add_draft_with_an_unread_volume(
    _part: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    def build(adapter: Any, fn: Any, hint: str) -> dict[str, Any]:
        fn({})
        return {"name": "Draft1", "change": {"volume_delta_mm3": None}, "before": {}}

    monkeypatch.setattr(pf, "build_feature", build)
    done = await _Mixin().add_draft(["pr1:s"], "Top Plane", 5)
    assert done.data["material"] is None


@pytest.mark.asyncio
async def test_add_rib(_part: dict[str, Any], monkeypatch: pytest.MonkeyPatch) -> None:
    sketches = ["Sketch1", "Sketch3"]
    selected: list[str] = []

    def select(adapter: Any, name: str, mark: int, append: bool) -> bool:
        selected.append(name)
        return name != "Sketch1"

    monkeypatch.setattr(features, "_profile_feature_names", lambda adapter: sketches)
    monkeypatch.setattr(features, "_select_named_feature", select)
    adapter = _Mixin()

    last = await adapter.add_rib(3)
    adapter._last_sketch_name = "Sketch3"
    tracked = await adapter.add_rib(3, both_sides=False, direction="normal")
    adapter._last_sketch_name = "Gone"
    fallback = await adapter.add_rib(3, reverse_material=True)
    named = await adapter.add_rib(3, sketch="Sketch1")
    missing = await adapter.add_rib(3, sketch="Sketch9")
    bad = await adapter.add_rib(3, direction="up")
    sketches.clear()
    none = await adapter.add_rib(3)

    assert last.data["sketch"] == "Sketch3" and tracked.data["direction"] == "normal"
    assert fallback.data["sketch"] == "Sketch3"
    calls = [args for kind, args in adapter.currentModel.FeatureManager.calls]
    assert calls[0] == (True, False, 0.003, 0, False, False, False, 0.0, False, False)
    assert calls[1][0] is False and calls[1][8] is True
    assert calls[2][4] is True
    assert "Sketch1' could not be selected" in (named.error or "")
    assert "No sketch 'Sketch9' for the rib (sketches: Sketch1, Sketch3)" in (
        missing.error or ""
    )
    assert "'parallel' or 'normal'" in (bad.error or "")
    assert "There is no sketch for the rib" in (none.error or "")


# ---- linear patterns ---------------------------------------------------------------


def test_pattern_request() -> None:
    req = pf.normalize_pattern([" Cut-Extrude1 "], "Right Plane", 4, 20)
    assert req == {
        "features": ["Cut-Extrude1"],
        "direction": ("name", "Right Plane"),
        "count": 4,
        "spacing_mm": 20.0,
        "direction2": None,
        "count2": 1,
        "spacing2_mm": None,
    }
    grid = pf.normalize_pattern(["C"], [50, 0, 0], 4, 20, "Top Plane", 2, 15)
    assert grid["direction"] == ("edge", [50.0, 0.0, 0.0]) and grid["count2"] == 2
    for args, message in (
        (([], "X", 2, 1), "features must be a non-empty list"),
        ((["C", ""], "X", 2, 1), "features must be a non-empty list"),
        (("C", "X", 2, 1), "features must be a non-empty list"),
        ((["C"], "X", 1, 1), "count must be a whole number of at least 2"),
        ((["C"], "X", True, 1), "count must be a whole number"),
        ((["C"], "X", 1001, 1), "count must be at most 1000"),
        ((["C"], "", 2, 1), "direction must be a point"),
        ((["C"], "X", 2, 0), "spacing_mm must be a positive number"),
        ((["C"], "X", 2, 1, "Y"), "needs direction2, count2 and spacing2_mm"),
        ((["C"], "X", 2, 1, "Y", 1, 1), "count2 must be a whole number"),
    ):
        with pytest.raises(ValueError, match=message):
            pf.normalize_pattern(*args)


def test_select_direction(monkeypatch: pytest.MonkeyPatch) -> None:
    from solidworks_mcp.adapters.solidworks import simulation_setup

    class _Selector:
        def __init__(self, adapter: Any) -> None:
            pass

        def faces(self) -> list[str]:
            return ["faces"]

    curve = {"curve": "linear"}
    picked: list[Any] = []
    monkeypatch.setattr(fs, "FaceEdgeSelector", _Selector)
    monkeypatch.setattr(
        simulation_setup,
        "edge_at_point",
        lambda adapter, faces, point, label: ("edge", curve),
    )
    monkeypatch.setattr(
        pf,
        "select_entities",
        lambda adapter, handles, mark, append: picked.append((handles, mark)),
    )
    monkeypatch.setattr(
        features,
        "_select_named_feature",
        lambda adapter, name, mark, append: name != "Nope",
    )
    adapter = _Adapter()

    assert pf._select_direction(adapter, "edge", [50.0, 0.0, 0.0], 1) == ""
    assert picked == [(["edge"], 1)]
    assert pf._select_direction(adapter, "name", "Axis1", 2) == "Axis1"
    with pytest.raises(LookupError, match="No reference axis or plane named 'Nope'"):
        pf._select_direction(adapter, "name", "Nope", 1)
    curve["curve"] = "circular"
    with pytest.raises(ValueError, match="is circular, not straight"):
        pf._select_direction(adapter, "edge", [0.0, 0.0, 0.0], 1)


class _PatternManager(_Manager):
    def FeatureLinearPattern5(self, *args: Any) -> Any:  # noqa: N802
        self.calls.append(("pattern", args))
        return object()


@pytest.mark.asyncio
async def test_pattern_linear(
    _part: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    directions: list[tuple[str, Any, int]] = []

    def select_direction(adapter: Any, kind: str, value: Any, mark: int) -> str:
        directions.append((kind, value, mark))
        return "" if kind == "edge" else str(value)

    monkeypatch.setattr(pf, "_select_direction", select_direction)
    monkeypatch.setattr(
        features,
        "_select_named_feature",
        lambda adapter, name, mark, append: name != "Gone",
    )
    adapter = _Mixin()
    adapter.currentModel.FeatureManager = _PatternManager()

    row = await adapter.pattern_linear(["Cut-Extrude1"], [50.0, 0.0, 0.0], 4, 20)
    grid = await adapter.pattern_linear(
        ["Cut-Extrude1"], "Axis1", 4, 20, True, "Top Plane", 2, 15, True
    )
    gone = await adapter.pattern_linear(["Gone"], "Right Plane", 2, 10)
    bad = await adapter.pattern_linear(["C"], "Right Plane", 1, 10)

    assert row.data["instances"] == 4 and row.data["count2"] is None
    assert row.data["reverse2"] is None
    assert grid.data["instances"] == 8 and grid.data["spacing2_mm"] == 15.0
    calls = [args for kind, args in adapter.currentModel.FeatureManager.calls]
    assert calls[0][:8] == (4, 0.02, 1, 0.01, False, False, "", "")
    assert calls[1][:8] == (4, 0.02, 2, 0.015, True, True, "Axis1", "Top Plane")
    assert directions[:3] == [
        ("edge", [50.0, 0.0, 0.0], 1),
        ("name", "Axis1", 1),
        ("name", "Top Plane", 2),
    ]
    assert "No feature named 'Gone' to pattern" in (gone.error or "")
    assert "count must be a whole number" in (bad.error or "")
