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
            CreateSelectData=lambda: SimpleNamespace(Mark=-1, X=None, Y=None, Z=None)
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
        self.picked: list[tuple[Any, Any, Any]] = []

    def Select4(self, append: bool, data: Any) -> bool:  # noqa: N802
        self.calls.append((append, data.Mark))
        self.picked.append((data.X, data.Y, data.Z))
        return self.ok


def test_select_entities() -> None:
    adapter = _Adapter()
    faces = [_Face(), _Face()]
    pf.select_entities(adapter, faces, 2, False)
    assert faces[0].calls == [(False, 2)] and faces[1].calls == [(True, 2)]
    assert faces[0].picked == [(None, None, None)]  # no pick point unless asked
    # A pick point goes to SOLIDWORKS in metres: where a hole starts.
    at = _Face()
    pf.select_entities(adapter, [at], 0, False, at_mm=[-45.0, 37.5, 30.0])
    assert at.picked == [(-0.045, 0.0375, 0.03)]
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

    def select(
        adapter: Any, handles: Any, mark: int, append: bool, at_mm: Any = None
    ) -> None:
        state["selected"].append((list(handles), mark, append))
        state.setdefault("picked_at", []).append(at_mm)

    monkeypatch.setattr(pf, "select_entities", select)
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


# ---- holes and threads ---------------------------------------------------------------


def test_iso_sizes_and_points() -> None:
    assert pf.iso_size(" m6 ") == "M6" and pf.iso_size("M6x1.0") == "M6"
    for bad in ("M7", None, "6"):
        with pytest.raises(ValueError, match="size must be an ISO metric size: M1.6"):
            pf.iso_size(bad)
    assert pf.hole_points([[1, 2, 3]]) == [[1.0, 2.0, 3.0]]
    for bad, message in (
        ([], "non-empty list"),
        ("x", "non-empty list"),
        ([[0, 0, 0]] * 51, "at most 50"),
        ([[0, 0]], r"must be an \[x, y, z\] point"),
    ):
        with pytest.raises(ValueError, match=message):
            pf.hole_points(bad)
    assert pf.thread_minor_mm("M20") == pytest.approx(17.29375, abs=1e-4)


def test_normalize_hole() -> None:
    through = pf.normalize_hole([[0, 0, 0]], "Simple", None, 10, None, None, None)
    assert through["end"] == "through_all" and through["wizard"] == {
        "type": 2,
        "fastener": 143,
        "size": "Ø10.0",
        "end": 1,
        "diameter_m": 0.01,
        "depth_m": 0.0,
        "values": [0.0] * 12,
    }
    blind = pf.normalize_hole([[0, 0, 0]], "simple", None, 10, "blind", 12, None)
    assert blind["wizard"]["end"] == 0 and blind["wizard"]["depth_m"] == 0.012
    assert blind["wizard"]["values"][1] == pytest.approx(2.0594885)
    tapped = pf.normalize_hole([[0, 0, 0]], "tapped", "M6", None, "blind", 12, None)
    assert tapped["thread_depth_mm"] == 10.0 and tapped["diameter_mm"] == 5.0
    assert tapped["wizard"]["size"] == "M6x1.0"
    assert tapped["wizard"]["values"][0] == 0.01
    assert tapped["wizard"]["values"][5] == pytest.approx(2.0594885)
    short = pf.normalize_hole([[0, 0, 0]], "tapped", "M6", None, "blind", 30, 10)
    assert short["thread_depth_mm"] == 10.0
    cbore = pf.normalize_hole([[0, 0, 0]], "counterbore", "M6", None, None, None, None)
    assert cbore["wizard"]["diameter_m"] == pytest.approx(0.0066)
    assert cbore["wizard"]["fastener"] == 139 and cbore["wizard"]["size"] == "M6"
    for args, message in (
        (("slot", None, 1, None, None, None), "hole_type must be one of"),
        (("simple", None, 1, "up_to_next", None, None), "takes end 'through_all' or"),
        (("countersink", "M6", None, "blind", 5, None), "takes end 'through_all'"),
        (("simple", "M6", None, None, None, None), "takes diameter_mm, not size"),
        (("tapped", None, 5, "blind", 5, None), "takes size .* not diameter_mm"),
        (("tapped", "M6", None, "blind", 10, 12), "must be shallower than the hole"),
        (("tapped", "M6", None, "blind", 10, 10), "must be shallower than the hole"),
        (("tapped", "M6", None, "blind", 1, None), "must be shallower than the hole"),
        (("simple", None, 10, None, None, 5), "applies to a tapped hole"),
        (("simple", None, 10, "blind", None, None), "depth_mm must be a positive"),
    ):
        with pytest.raises(ValueError, match=message):
            pf.normalize_hole([[0, 0, 0]], *args)


def test_hole_read_back() -> None:
    raw = {
        "TapDrillDiameter": 0.005,
        "ThreadDepth": 0.01,
        "CounterSinkAngle": 1.5707963,
        "DrillAngle": 0.0,
        "ThruHoleDiameter": "x",
        "CounterBoreDepth": None,
        "CosmeticThreadType": 1,
    }
    assert pf.hole_read_back(raw) == {
        "tap_drill_diameter_mm": 5.0,
        "thread_depth_mm": 10.0,
        "countersink_angle_deg": 90.0,
    }
    assert pf.hole_read_back({"DrillAngle": "x"}) == {}


class _FaceInfo(SimpleNamespace):
    pass


def test_faces_of_points(monkeypatch: pytest.MonkeyPatch) -> None:
    flat = _FaceInfo(index=1, is_planar=True)
    other = _FaceInfo(index=2, is_planar=True)
    curved = _FaceInfo(index=3, is_planar=False)

    class _Selector:
        def __init__(self, adapter: Any) -> None:
            pass

        def faces(self) -> list[Any]:
            return []

        def face_at_point(self, faces: list[Any], point: list[float]) -> Any:
            return {0.0: flat, 1.0: other, 2.0: curved}.get(point[0]) or (
                _ for _ in ()
            ).throw(LookupError("off"))

    monkeypatch.setattr(fs, "FaceEdgeSelector", _Selector)
    adapter = _Adapter()
    assert pf.faces_of_points(adapter, [[0.0, 0, 0], [0.0, 1, 0]]) is flat
    with pytest.raises(ValueError, match="all lie on one planar face"):
        pf.faces_of_points(adapter, [[0.0, 0, 0], [1.0, 0, 0]])
    with pytest.raises(ValueError, match="curved one"):
        pf.faces_of_points(adapter, [[2.0, 0, 0]])
    with pytest.raises(
        LookupError, match=r"Hole centre \[9.0, 0, 0\] mm is not on a face"
    ):
        pf.faces_of_points(adapter, [[9.0, 0, 0]])


class _MathPoint:
    def __init__(self, data: list[float]) -> None:
        self.data = data

    def MultiplyTransform(self, transform: Any) -> Any:  # noqa: N802
        return SimpleNamespace(ArrayData=[c + transform.shift for c in self.data])


class _Transform:
    def __init__(self, shift: float) -> None:
        self.shift = shift

    def Inverse(self) -> Any:  # noqa: N802
        return _Transform(-self.shift)


class _App:
    def GetMathUtility(self) -> Any:  # noqa: N802
        return SimpleNamespace(CreatePoint=lambda data: _MathPoint(list(data)))


@pytest.fixture
def _doubles(monkeypatch: pytest.MonkeyPatch) -> None:
    from solidworks_mcp.adapters.solidworks import simulation as sim

    monkeypatch.setattr(sim, "_variant", lambda kind, value: value)


@pytest.mark.usefixtures("_doubles")
def test_sketch_transforms() -> None:
    adapter = _Adapter()
    adapter.swApp = _App()  # type: ignore[attr-defined]
    assert pf._to_sketch(adapter, _Transform(1.0), [15.0, 20.0, 0.0]) == [
        1.015,
        1.02,
        1.0,
    ]
    assert pf._to_model(adapter, _Transform(1.0), [1.015, 1.02, 1.0]) == [
        15.0,
        20.0,
        0.0,
    ]


class _Point:
    def __init__(self, x: float, y: float) -> None:
        self.X, self.Y = x, y

    def SetCoords(self, x: float, y: float, z: float) -> None:  # noqa: N802
        self.X, self.Y = x, y


class _Sketch:
    def __init__(self, points: list[_Point]) -> None:
        self.points = points
        self.ModelToSketchTransform = _Transform(0.0)

    def GetSketchPoints2(self) -> list[_Point]:  # noqa: N802
        return self.points


class _SketchManager:
    def __init__(self, sketch: _Sketch) -> None:
        self.sketch = sketch
        self.calls: list[str] = []

    def CreatePoint(self, x: float, y: float, z: float) -> None:  # noqa: N802
        self.sketch.points.append(_Point(x, y))

    def InsertSketch(self, update: bool) -> None:  # noqa: N802
        self.calls.append("exit")


class _HoleModel(_Model):
    def __init__(self, sketch: _Sketch) -> None:
        super().__init__()
        self.SketchManager = _SketchManager(sketch)

    def EditSketch(self) -> None:  # noqa: N802
        self.calls.append("edit")


def _hole_feature(sketch: _Sketch | None, selects: bool = True) -> Any:
    sub = SimpleNamespace(
        GetSpecificFeature2=lambda: sketch, Select2=lambda append, mark: selects
    )
    return SimpleNamespace(GetFirstSubFeature=lambda: sub)


@pytest.mark.usefixtures("_doubles")
def test_place_hole_points() -> None:
    sketch = _Sketch([_Point(-0.01507, 0.00009)])
    adapter = _Adapter()
    adapter.currentModel = _HoleModel(sketch)
    adapter.swApp = _App()  # type: ignore[attr-defined]

    centres = pf.place_hole_points(
        adapter, _hole_feature(sketch), [[-15.0, 0.0, 0.0], [15.0, 0.0, 0.0]]
    )

    assert centres == [[-15.0, 0.0, 0.0], [15.0, 0.0, 0.0]]
    assert adapter.currentModel.calls[-2:] == ["edit", "rebuild"]
    assert adapter.currentModel.SketchManager.calls == ["exit"]


def test_place_hole_points_failures() -> None:
    adapter = _Adapter()
    adapter.currentModel = _HoleModel(_Sketch([]))
    with pytest.raises(RuntimeError, match="position sketch could not be read"):
        pf.place_hole_points(adapter, _hole_feature(_Sketch([])), [[0.0, 0.0, 0.0]])
    with pytest.raises(RuntimeError, match="position sketch could not be read"):
        pf.place_hole_points(
            adapter, SimpleNamespace(GetFirstSubFeature=lambda: None), [[0.0, 0, 0]]
        )
    sketch = _Sketch([_Point(0.0, 0.0)])
    with pytest.raises(RuntimeError, match="could not be selected"):
        pf.place_hole_points(
            adapter, _hole_feature(sketch, selects=False), [[0.0, 0, 0]]
        )


class _HoleData(SimpleNamespace):
    def AccessSelections(self, model: Any, component: Any) -> bool:  # noqa: N802
        return True


def test_read_hole(monkeypatch: pytest.MonkeyPatch) -> None:
    data = _HoleData(TapDrillDiameter=0.005, ThreadDepth=0.01, CosmeticThreadType=0)
    modified: list[Any] = []

    def modify(d: Any, model: Any, component: Any) -> bool:
        modified.append(d.CosmeticThreadType)
        return True

    feature = SimpleNamespace(GetDefinition=lambda: data, ModifyDefinition=modify)
    adapter = _Adapter()

    tapped = pf.read_hole(adapter, feature, cosmetic=True)
    plain = pf.read_hole(adapter, feature, cosmetic=False)

    assert modified == [1]
    assert tapped == {
        "tap_drill_diameter_mm": 5.0,
        "thread_depth_mm": 10.0,
        "cosmetic_thread": True,
    }
    assert "cosmetic_thread" not in plain
    assert pf.read_hole(adapter, SimpleNamespace(), cosmetic=False) == {}
    refused = SimpleNamespace(
        GetDefinition=lambda: _HoleData(), ModifyDefinition=lambda *a: False
    )
    with pytest.raises(
        RuntimeError, match="did not add the tapped hole's cosmetic thread"
    ):
        pf.read_hole(adapter, refused, cosmetic=True)


class _HoleManager(_PatternManager):
    def __init__(self, makes: bool = True) -> None:
        super().__init__()
        self.makes = makes

    def HoleWizard5(self, *args: Any) -> Any:  # noqa: N802
        self.calls.append(("hole", args))
        return object() if self.makes else None

    def InsertCosmeticThread3(self, *args: Any) -> Any:  # noqa: N802
        self.calls.append(("thread", args))
        if not self.makes:
            return None
        data = SimpleNamespace(ThreadCallout="M20", BlindDepth=0.03, Diameter=0.017252)
        return SimpleNamespace(Name="Cosmetic Thread1", GetDefinition=lambda: data)


class _Extension:
    def __init__(self, ok: bool = True) -> None:
        self.ok = ok
        self.calls: list[tuple[Any, ...]] = []

    def SelectByID2(self, *args: Any) -> bool:  # noqa: N802
        self.calls.append(args)
        return self.ok


@pytest.mark.asyncio
async def test_add_hole(_part: dict[str, Any], monkeypatch: pytest.MonkeyPatch) -> None:
    face = SimpleNamespace(handle="top face")
    monkeypatch.setattr(pf, "faces_of_points", lambda adapter, points: face)
    monkeypatch.setattr(
        pf, "read_hole", lambda adapter, f, cosmetic: {"cosmetic_thread": cosmetic}
    )
    monkeypatch.setattr(pf, "place_hole_points", lambda adapter, f, points: points)
    adapter = _Mixin()
    manager = _HoleManager()
    adapter.currentModel.FeatureManager = manager
    adapter.currentModel.Extension = _Extension()

    tapped = await adapter.add_hole(
        [[-15, 20, 0], [15, 20, 0]], "tapped", "M6", None, "blind", 12
    )
    adapter.currentModel.FeatureManager = _HoleManager(makes=False)
    none = await adapter.add_hole([[0, 20, 0]], "simple", None, 10)

    def refuse(*args: Any, **kwargs: Any) -> None:
        raise RuntimeError("Entity 1 of 1 could not be selected.")

    monkeypatch.setattr(pf, "select_entities", refuse)
    unpicked = await adapter.add_hole([[0, 20, 0]], "simple", None, 10)
    bad = await adapter.add_hole([[0, 20, 0]], "slot", None, 10)

    assert tapped.data["count"] == 2 and tapped.data["size"] == "M6"
    assert tapped.data["read_back"] == {"cosmetic_thread": True}
    assert tapped.data["asked"] == {
        "diameter_mm": 5.0,
        "depth_mm": 12.0,
        "thread_depth_mm": 10.0,
    }
    # The face found by geometry is selected, never one picked by SelectByID2.
    assert _part["selected"][0] == (["top face"], 0, False)
    # ... picked at the first centre, where the wizard starts the hole.
    assert _part["picked_at"][0] == [-15.0, 20.0, 0.0]
    assert adapter.currentModel.Extension.calls == []
    hole = manager.calls[0][1]
    assert hole[:8] == (4, 8, 147, "M6x1.0", 0, 0.005, 0.012, -1.0)
    assert hole[8] == 0.01 and hole[13] == pytest.approx(2.0594885)
    assert "made no Ø10.0 simple hole" in (none.error or "")
    assert "face under the first hole centre could not be selected" in (
        unpicked.error or ""
    )
    assert "hole_type must be one of" in (bad.error or "")


@pytest.mark.asyncio
async def test_add_cosmetic_thread(
    _part: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    from solidworks_mcp.adapters.solidworks import simulation_setup

    class _Selector:
        def __init__(self, adapter: Any) -> None:
            pass

        def faces(self) -> list[str]:
            return []

    curve = {"curve": "circular", "radius_mm": 10.0}
    monkeypatch.setattr(fs, "FaceEdgeSelector", _Selector)
    monkeypatch.setattr(
        simulation_setup,
        "edge_at_point",
        lambda adapter, faces, point, label: ("edge", curve),
    )
    monkeypatch.setattr(
        pf, "snapshot", lambda adapter: {"volume_mm3": 18849.556, "body_count": 1}
    )
    adapter = _Mixin()
    manager = _HoleManager()
    adapter.currentModel.FeatureManager = manager

    done = await adapter.add_cosmetic_thread([60, 10, 0], "m20", 30)
    adapter.currentModel.FeatureManager = _HoleManager(makes=False)
    refused = await adapter.add_cosmetic_thread([60, 10, 0], "M20", 30)
    curve["curve"] = "linear"
    straight = await adapter.add_cosmetic_thread([60, 10, 0], "M20", 30)
    bad_edge = await adapter.add_cosmetic_thread([60, 10], "M20", 30)
    bad_size = await adapter.add_cosmetic_thread([60, 10, 0], "M7", 30)

    assert done.data == {
        "name": "Cosmetic Thread1",
        "size": "M20",
        "callout": "M20",
        "length_mm": 30.0,
        "minor_diameter_mm": 17.252,
        "edge_radius_mm": 10.0,
        "change": {
            "volume_before_mm3": 18849.556,
            "volume_after_mm3": 18849.556,
            "volume_delta_mm3": 0.0,
            "body_count_before": 1,
            "body_count_after": 1,
        },
    }
    sent = manager.calls[0][1]
    assert sent[:3] == (8, "Machine Threads", "M20") and sent[4:] == (0, 0.03, "")
    assert sent[3] == pytest.approx(0.0172938, abs=1e-7)
    assert "did not add the M20 cosmetic thread" in (refused.error or "")
    assert "is linear; a cosmetic thread goes on a circular edge" in (
        straight.error or ""
    )
    assert "edge must be an [x, y, z] point" in (bad_edge.error or "")
    assert "size must be an ISO metric size" in (bad_size.error or "")


# ---- combining and splitting bodies ---------------------------------------------------


def test_normalize_combine_and_plane() -> None:
    add = pf.normalize_combine(" Add ", [[0, 0, 0], [1, 0, 0]], None)
    assert add == {
        "operation": "add",
        "code": 15903,
        "bodies": [[0.0, 0.0, 0.0], [1.0, 0.0, 0.0]],
        "main_body": None,
    }
    sub = pf.normalize_combine("subtract", [[1, 0, 0]], [0, 0, 0])
    assert sub["code"] == 15902 and sub["main_body"] == [0.0, 0.0, 0.0]
    for args, message in (
        (("join", [], None), "operation must be one of add"),
        (("add", "x", None), "bodies must be a list"),
        (("add", [[0, 0]], None), "bodies must be a list"),
        (("subtract", [[1, 0, 0]], None), "subtract needs main_body"),
        (("subtract", [], [0, 0, 0]), "at least one body to take away"),
        (
            ("common", [[0, 0, 0], [1, 0, 0]], [0, 0, 0]),
            "main_body applies to subtract",
        ),
        (("common", [[0, 0, 0]], None), "common needs at least two bodies"),
    ):
        with pytest.raises(ValueError, match=message):
            pf.normalize_combine(*args)
    assert pf.plane_name(" Right Plane ") == "Right Plane"
    for bad in ("", None):
        with pytest.raises(ValueError, match="plane must be a reference plane's name"):
            pf.plane_name(bad)


def test_body_at_point_and_volumes(monkeypatch: pytest.MonkeyPatch) -> None:
    body = SimpleNamespace(Name="Boss-Extrude2")

    class _Selector:
        def __init__(self, adapter: Any) -> None:
            pass

        def faces(self) -> list[Any]:
            return []

        def face_at_point(self, faces: list[Any], point: list[float]) -> Any:
            if point[0] > 100:
                raise LookupError("off")
            target = body if point[0] >= 0 else None
            return SimpleNamespace(handle=SimpleNamespace(GetBody=lambda: target))

    monkeypatch.setattr(fs, "FaceEdgeSelector", _Selector)
    adapter = _Adapter()
    assert pf.body_at_point(adapter, [0.0, 0.0, 0.0]) == (body, "Boss-Extrude2")
    with pytest.raises(LookupError, match="not on a face of a solid body"):
        pf.body_at_point(adapter, [500.0, 0.0, 0.0])
    with pytest.raises(LookupError, match="could not be read"):
        pf.body_at_point(adapter, [-1.0, 0.0, 0.0])

    bodies = [SimpleNamespace(Name="A"), SimpleNamespace(Name="B")]
    monkeypatch.setattr(io, "_solid_bodies", lambda adapter, part: bodies)
    monkeypatch.setattr(
        io,
        "_bodies_volume_mm3",
        lambda adapter, b: 8000.00004 if b[0].Name == "A" else None,
    )
    assert pf.body_volumes(adapter) == [
        {"name": "A", "volume_mm3": 8000.0},
        {"name": "B", "volume_mm3": None},
    ]


class _BodyManager(_HoleManager):
    def __init__(self, makes: bool = True, pieces: list[Any] | None = None) -> None:
        super().__init__(makes)
        self.pieces = pieces if pieces is not None else ["p1", "p2"]

    def InsertCombineFeature(self, *args: Any) -> Any:  # noqa: N802
        self.calls.append(("combine", args))
        return object() if self.makes else None

    def PreSplitBody(self) -> Any:  # noqa: N802
        return self.pieces

    def PostSplitBody2(self, *args: Any) -> Any:  # noqa: N802
        self.calls.append(("split", args))
        return object() if self.makes else None


@pytest.fixture
def _bodies(monkeypatch: pytest.MonkeyPatch, _doubles: None) -> None:
    monkeypatch.setattr(
        pf,
        "body_at_point",
        lambda adapter, point: (f"body{point[0]:g}", f"B{point[0]:g}"),
    )
    monkeypatch.setattr(
        pf, "body_volumes", lambda adapter: [{"name": "B0", "volume_mm3": 1.0}]
    )


@pytest.mark.asyncio
@pytest.mark.usefixtures("_bodies")
async def test_combine_bodies(_part: dict[str, Any]) -> None:
    adapter = _Mixin()
    manager = _BodyManager()
    adapter.currentModel.FeatureManager = manager

    add = await adapter.combine_bodies("add", [[0, 0, 0], [1, 0, 0]])
    sub = await adapter.combine_bodies("subtract", [[1, 0, 0]], [0, 0, 0])
    same = await adapter.combine_bodies("add", [[0, 0, 0], [0, 0, 0]])
    inside = await adapter.combine_bodies("subtract", [[0, 0, 0]], [0, 0, 0])
    adapter.currentModel.FeatureManager = _BodyManager(makes=False)
    refused = await adapter.combine_bodies("common", [[0, 0, 0], [1, 0, 0]])
    bad = await adapter.combine_bodies("join", [], None)

    assert add.data["bodies"] == ["B0", "B1"] and add.data["main_body"] is None
    assert sub.data["main_body"] == "B0" and sub.data["bodies"] == ["B1"]
    (_k, add_args), (_k2, sub_args) = manager.calls
    assert add_args == (15903, None, ["body0", "body1"])
    assert sub_args == (15902, "body0", ["body1"])
    assert "name the same body" in (same.error or "")
    assert "also in bodies" in (inside.error or "")
    assert "refused to common the bodies" in (refused.error or "")
    assert "operation must be one of" in (bad.error or "")


@pytest.mark.asyncio
@pytest.mark.usefixtures("_bodies")
async def test_split_body(_part: dict[str, Any]) -> None:
    adapter = _Mixin()
    manager = _BodyManager()
    adapter.currentModel.FeatureManager = manager

    done = await adapter.split_body(" Right Plane ")
    adapter.currentModel.FeatureManager = _BodyManager(pieces=[])
    misses = await adapter.split_body("Top Plane")
    adapter.currentModel.FeatureManager = _BodyManager(makes=False)
    refused = await adapter.split_body("Front Plane")
    bad = await adapter.split_body("")

    assert done.data["plane"] == "Right Plane"
    assert done.data["bodies_after"] == [{"name": "B0", "volume_mm3": 1.0}]
    assert manager.calls[0][1] == (["p1", "p2"], False, [None, None], ["", ""], "")
    assert _part["selected"][0] == ("Right Plane", 1, False)
    assert "'Top Plane' does not cut any solid body" in (misses.error or "")
    assert "did not split the part with 'Front Plane'" in (refused.error or "")
    assert "plane must be a reference plane's name" in (bad.error or "")
