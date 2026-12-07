"""Exploded views (``exploded_views``), pure and over fake COM.

The fakes follow the 2026-12-05 probe (com-api-pitfalls #71): an explode
step needs the exploded view, which arrives with an automatic "Chain1" step;
components go under mark 1 and an assembly plane under mark 2; index 2 is the
plane's normal; the view is shown by name.
"""

from __future__ import annotations

from typing import Any

import pytest

from solidworks_mcp.adapters.base import AdapterResult, AdapterResultStatus
from solidworks_mcp.adapters.solidworks import exploded_views as ev
from solidworks_mcp.adapters.solidworks import io

# ---- pure helpers ------------------------------------------------------------------


def test_step_request() -> None:
    assert ev.step_request([" a-1 "], "+X", 30) == {
        "components": ["a-1"],
        "axis": "x",
        "distance_mm": 30.0,
    }
    for bad in ([], None, "a-1"):
        with pytest.raises(ValueError, match="components must list"):
            ev.step_request(bad, "x", 1)
    with pytest.raises(ValueError, match="Each component must be"):
        ev.step_request([" "], "x", 1)
    with pytest.raises(ValueError, match="axis must be one of"):
        ev.step_request(["a-1"], "w", 1)
    for bad in (0, -1, True, "5", float("nan")):
        with pytest.raises(ValueError, match="distance_mm must be a positive"):
            ev.step_request(["a-1"], "x", bad)


def test_moves_and_messages() -> None:
    assert ev.expected_move("-z", 40) == [0.0, 0.0, -40.0]
    assert ev.expected_move("y", 20) == [0.0, 20.0, 0.0]
    identity = [1, 0, 0, 0, 1, 0, 0, 0, 1]
    before = {"a": identity + [0.0, 0.0, 0.0, 1], "b": identity + [0.01, 0, 0, 1]}
    after = {"a": identity + [0.03, 0.0, 0.0, 1], "b": None}
    moved = ev.moves(before, after, ["a", "b"])
    assert moved == {"a": [30.0, 0.0, 0.0], "b": None}
    assert ev.off_target(moved, [30.0, 0.0, 0.0]) == ["b"]
    assert ev.off_target({"a": [29.0, 0, 0]}, [30.0, 0.0, 0.0]) == ["a"]
    assert ev.origin_mm([1, 2]) is None
    assert ev.match_name("A-1", ["a-1"]) == "a-1" and ev.match_name("x", []) is None
    assert ev.unknown("component", "x", [], "list_components") == (
        "No component named 'x'; the assembly has: none. Use list_components."
    )


# ---- fake COM ----------------------------------------------------------------------

AXIS_OF = {"Right Plane": 0, "Top Plane": 1, "Front Plane": 2}


class _Step:
    def __init__(
        self, name: str, parts: list[str], distance: float, move: list[float]
    ) -> None:
        self.Name, self.parts, self.ExplodeDistance, self.move = (
            name,
            parts,
            distance,
            move,
        )

    def GetNumOfComponents(self) -> int:  # noqa: N802
        return len(self.parts)

    def GetComponentName(self, i: int) -> str:  # noqa: N802
        return self.parts[i]

    def GetComponentXform(self) -> list[float]:  # noqa: N802
        return [1, 0, 0, 0, 1, 0, 0, 0, 1, *self.move, 1]


class _Config:
    def __init__(self, doc: _Assembly, name: str) -> None:
        self.doc, self.Name = doc, name

    @property
    def steps(self) -> list[_Step]:
        view = self.doc.current.get(self.Name)
        return self.doc.views[view]["steps"] if view else []

    @steps.setter
    def steps(self, value: list[_Step]) -> None:
        self.doc.views[self.doc.current[self.Name]]["steps"] = value

    def GetNumberOfExplodeSteps(self) -> int:  # noqa: N802
        return len(self.steps)

    def GetExplodeStep(self, i: int) -> _Step:  # noqa: N802
        return self.steps[i]

    def DeleteExplodeStep(self, name: str) -> bool:  # noqa: N802
        if self.doc.stuck:
            return False
        self.steps = [s for s in self.steps if s.Name != name]
        return True

    def AddExplodeStep2(self, dist, index, reverse, *rest) -> Any:  # noqa: N802, ANN001
        doc = self.doc
        if doc.refuse or self.Name not in doc.current:
            return None
        parts = [n for n, m in doc.selected if m == 1]
        plane = next(n for n, m in doc.selected if m == 2)
        move = [0.0, 0.0, 0.0]
        move[AXIS_OF[plane]] = (-dist if reverse else dist) * doc.scale
        step = _Step(f"Explode Step{len(self.steps) + 1}", parts, dist, move)
        self.steps.append(step)
        return step


class _Ext:
    def __init__(self, doc: _Assembly) -> None:
        self.doc = doc

    def SelectByID2(self, name: str, kind: str, x, y, z, append, mark, *rest) -> bool:  # noqa: N802, ANN001
        bare = name.split("@")[0]
        if kind == "PLANE" and bare not in AXIS_OF:
            return False
        if kind == "COMPONENT" and bare in self.doc.unselectable:
            return False
        self.doc.selected.append((bare, mark))
        return True


class _Assembly:
    """Exploded views per configuration, as probed (#71, #103)."""

    def __init__(self) -> None:
        self.views: dict[str, dict[str, Any]] = {}
        self.current: dict[str, str] = {}
        self.made = 0
        self.shown = False
        self.selected: list[tuple[str, int]] = []
        self.refuse = False
        self.stuck = False
        self.scale = 1.0  # how far a step really moves, relative to asked
        self.show_ok = True
        self.create_ok = True
        self.unselectable: set[str] = set()
        self.auto_ok = True
        self.auto_moves: dict[str, list[float]] = {}
        self.configs = {"Default": _Config(self, "Default")}
        self.active = "Default"
        self.Extension = _Ext(self)

    @property
    def config(self) -> _Config:
        return self.configs[self.active]

    def _new_view(self, steps: list[_Step]) -> None:
        self.made += 1
        name = f"Exploded View{self.made}"
        self.views[name] = {"config": self.active, "steps": steps}
        self.current[self.active] = name

    def GetActiveConfiguration(self) -> _Config:  # noqa: N802
        return self.config

    def GetConfigurationNames(self) -> tuple[str, ...]:  # noqa: N802
        return tuple(self.configs)

    def ShowConfiguration2(self, name: str) -> bool:  # noqa: N802
        if name not in self.configs:
            return False
        self.active, self.shown = name, False
        return True

    def ClearSelection2(self, all_: bool) -> None:  # noqa: N802
        self.selected = []

    def IsExploded(self) -> bool:  # noqa: N802
        return self.shown

    def GetTitle(self) -> str:  # noqa: N802
        return "Assem1.SLDASM"

    def EditRebuild3(self) -> bool:  # noqa: N802
        return True

    def CreateExplodedView(self) -> bool:  # noqa: N802
        if self.create_ok:
            self._new_view([_Step("Chain1", ["a-1", "b-1"], 0.0, [0, 0, 0.029])])
            self.shown = True
        return True

    def ShowExploded2(self, show: bool, name: str) -> bool:  # noqa: N802
        view = self.views.get(name)
        if not self.show_ok or view is None or view["config"] != self.active:
            return False
        if show:
            self.current[self.active] = name
            self.shown = True
        elif self.current.get(self.active) == name:
            self.shown = False
        return True

    def GetExplodedViewNames2(self, config: str) -> Any:  # noqa: N802
        names = tuple(v for v, d in self.views.items() if d["config"] == config)
        return names or None

    def AutoExplode(self) -> bool:  # noqa: N802
        if not self.auto_ok:
            return False
        # shown only after ShowExploded2, to cover that path
        self._new_view([_Step("Chain1", ["a-1", "b-1"], 0.0, [0, 0, 0])])
        self.auto_moves = {"b-1": [0.0, 0.0, 0.033]}
        return True


class _Mixin(ev.SolidWorksExplodedViewsMixin):
    def __init__(self) -> None:
        self.currentModel = _Assembly()

    def _attempt(self, fn: Any, default: Any = None) -> Any:
        try:
            return fn()
        except Exception:  # noqa: BLE001 - mirror the adapter
            return default

    def _handle_com_operation(self, name: str, fn: Any) -> Any:
        try:
            return AdapterResult(status=AdapterResultStatus.SUCCESS, data=fn())
        except Exception as exc:  # noqa: BLE001 - mirror the adapter
            return AdapterResult(
                status=AdapterResultStatus.ERROR, error=f"Error in {name}: {exc}"
            )


def _transforms(adapter: Any, asm: Any) -> dict[str, Any]:
    doc = adapter.currentModel
    out = {}
    for name in ("a-1", "b-1"):
        origin = [0.0, 0.0, 0.0]
        if doc.shown:
            for step in doc.config.steps:
                if name in step.parts:
                    origin = [o + m for o, m in zip(origin, step.move, strict=True)]
            extra = doc.auto_moves.get(name, [0.0, 0.0, 0.0])
            origin = [o + m for o, m in zip(origin, extra, strict=True)]
        out[name] = [1, 0, 0, 0, 1, 0, 0, 0, 1, *origin, 1]
    return out


@pytest.fixture
def asm(monkeypatch: pytest.MonkeyPatch) -> _Mixin:
    monkeypatch.setattr(io._sw_type_info, "flagged", lambda obj, name: obj)
    monkeypatch.setattr(
        "solidworks_mcp.adapters.solidworks.com_utils.flag", lambda *a: None
    )
    monkeypatch.setattr(io, "_doc_type", lambda adapter: 2)
    monkeypatch.setattr(io, "_component_transforms", _transforms)

    class _Box:
        value = 0

    monkeypatch.setattr(io, "_byref_int", _Box)
    monkeypatch.setattr(ev, "_null", lambda: None)
    return _Mixin()


@pytest.mark.asyncio
async def test_steps_list_show_and_delete(asm: _Mixin) -> None:
    doc = asm.currentModel

    empty = await asm.list_explode_steps()
    first = await asm.add_explode_step(["B-1"], "x", 30)
    second = await asm.add_explode_step(["b-1"], "-z", 40)
    collapsed = await asm.set_exploded(False)
    exploded = await asm.set_exploded(True)
    deleted = await asm.delete_explode_step("explode step1")

    assert empty.data == {
        "steps": [],
        "exploded": False,
        "configuration": "Default",
        "view": None,
        "views": [],
        "views_by_configuration": {"Default": []},
    }
    assert first.data["moved_mm"] == {"b-1": [30.0, 0.0, 0.0]}
    assert [s["name"] for s in first.data["steps"]] == ["Explode Step1"]  # Chain1 gone
    assert first.data["view"] == "Exploded View1" and first.data["exploded"] is True
    assert second.data["steps"][1]["move_mm"] == [0.0, 0.0, -40.0]
    assert ("Front Plane", 2) not in doc.selected  # cleared after
    assert collapsed.data["exploded"] is False and exploded.data["exploded"] is True
    assert deleted.data["deleted"] == "Explode Step1"
    assert [s["name"] for s in deleted.data["steps"]] == ["Explode Step2"]


@pytest.mark.asyncio
async def test_a_collapsed_view_is_shown_before_a_step(asm: _Mixin) -> None:
    doc = asm.currentModel
    await asm.add_explode_step(["a-1"], "y", 20)
    await asm.set_exploded(False)

    again = await asm.add_explode_step(["a-1"], "y", 10)

    assert doc.shown is True
    assert again.data["moved_mm"] == {"a-1": [0.0, 10.0, 0.0]}


@pytest.mark.asyncio
async def test_refusals(asm: _Mixin) -> None:
    doc = asm.currentModel

    bad = await asm.add_explode_step([], "x", 1)
    unknown = await asm.add_explode_step(["c-1"], "x", 1)
    no_view = await asm.set_exploded(True)
    bad_flag = await asm.set_exploded("yes")  # type: ignore[arg-type]
    doc.unselectable = {"a-1"}
    unselected = await asm.add_explode_step(["a-1"], "x", 1)
    doc.unselectable = set()
    doc.refuse = True
    refused = await asm.add_explode_step(["a-1"], "x", 1)
    doc.refuse = False
    doc.scale = 0.5
    short = await asm.add_explode_step(["a-1"], "x", 10)
    doc.scale = 1.0
    bad_name = await asm.delete_explode_step(" ")
    gone = await asm.delete_explode_step("Nope")
    await asm.add_explode_step(["a-1"], "x", 5)
    doc.stuck = True
    kept = await asm.delete_explode_step("Explode Step1")
    doc.stuck = False
    doc.show_ok = False
    stuck_view = await asm.set_exploded(False)

    assert "components must list" in (bad.error or "")
    assert "No component named 'c-1'" in (unknown.error or "")
    assert "has no exploded view yet" in (no_view.error or "")
    assert "exploded must be true" in (bad_flag.error or "")
    assert "did not select component 'a-1'" in (unselected.error or "")
    assert "did not add the explode step" in (refused.error or "")
    assert "did not move a-1 by [10.0, 0.0, 0.0] mm" in (short.error or "")
    assert "name must be an explode step's name" in (bad_name.error or "")
    assert "No explode step named 'Nope'" in (gone.error or "")
    assert "did not delete explode step 'Explode Step1'" in (kept.error or "")
    assert "did not collapse the view" in (stuck_view.error or "")


@pytest.mark.asyncio
async def test_a_missing_plane(asm: _Mixin) -> None:
    del AXIS_OF["Front Plane"]
    try:
        result = await asm.add_explode_step(["a-1"], "z", 5)
    finally:
        AXIS_OF["Front Plane"] = 2

    assert "has no 'Front Plane' to explode along z" in (result.error or "")


@pytest.mark.asyncio
async def test_needs_an_assembly(asm: _Mixin, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(io, "_doc_type", lambda adapter: 1)
    part = await asm.list_explode_steps()
    asm.currentModel = None
    none = await asm.set_exploded(True)

    assert part.error == "list_explode_steps requires an active assembly document."
    assert none.error == "No active model"


def test_view_helpers() -> None:
    assert ev.view_list(None) == [] and ev.view_list("V1") == ["V1"]
    assert ev.view_list(("V1", "V2")) == ["V1", "V2"]
    assert ev.current_view("V2", ["V1", "V2"]) == "V2"
    assert ev.current_view("Gone", ["V1"]) == "V1"
    assert ev.current_view(None, ["V1", "V2"]) is None
    assert ev.view_request(None) is None and ev.view_request(" V1 ") == "V1"
    for bad in ("", 3):
        with pytest.raises(ValueError, match="view must be an exploded view's name"):
            ev.view_request(bad)


@pytest.mark.asyncio
async def test_two_views_and_a_second_configuration(asm: _Mixin) -> None:
    doc = asm.currentModel
    await asm.add_explode_step(["b-1"], "x", 30)
    second = await asm.add_exploded_view()
    await asm.add_explode_step(["b-1"], "y", 20)
    first_again = await asm.set_exploded(True, "exploded view1")
    doc.configs["Spread"] = _Config(doc, "Spread")
    doc.ShowConfiguration2("Spread")
    third = await asm.add_exploded_view()
    await asm.add_explode_step(["b-1"], "z", 40)
    collapsed = await asm.set_exploded(False)
    across = await asm.set_exploded(True, "Exploded View2")

    assert second.data["added"] == "Exploded View2" and second.data["steps"] == []
    assert second.data["views"] == ["Exploded View1", "Exploded View2"]
    assert first_again.data["view"] == "Exploded View1"
    assert [s["move_mm"] for s in first_again.data["steps"]] == [[30.0, 0.0, 0.0]]
    assert third.data["configuration"] == "Spread"
    assert third.data["views_by_configuration"] == {
        "Default": ["Exploded View1", "Exploded View2"],
        "Spread": ["Exploded View3"],
    }
    assert collapsed.data["exploded"] is False
    assert across.data["configuration"] == "Default"  # switched for the view
    assert across.data["view"] == "Exploded View2" and doc.active == "Default"
    assert [s["move_mm"] for s in across.data["steps"]] == [[0.0, 20.0, 0.0]]


@pytest.mark.asyncio
async def test_view_refusals(asm: _Mixin) -> None:
    doc = asm.currentModel
    bad = await asm.set_exploded(True, " ")
    unknown = await asm.set_exploded(True, "Exploded View9")
    doc.create_ok = False
    not_made = await asm.add_exploded_view()
    doc.create_ok = True
    await asm.add_explode_step(["a-1"], "x", 5)
    doc.stuck = True  # the chain step will not delete
    not_current = await asm.add_exploded_view()

    assert "view must be an exploded view's name" in (bad.error or "")
    assert "No exploded view named 'Exploded View9'" in (unknown.error or "")
    assert "did not add an exploded view to Default" in (not_made.error or "")
    assert "but it is not the current, empty view" in (not_current.error or "")


@pytest.mark.asyncio
async def test_collapse_finds_the_shown_view(asm: _Mixin) -> None:
    doc = asm.currentModel
    await asm.add_explode_step(["a-1"], "x", 5)
    await asm.add_exploded_view()
    asm._explode_shown = {}  # nothing remembered, two views: current unknown

    listed = await asm.list_explode_steps()
    collapsed = await asm.set_exploded(False)
    shown = await asm.set_exploded(True)

    assert listed.data["view"] is None
    assert collapsed.data["exploded"] is False  # tried each view in turn
    assert shown.data["view"] == "Exploded View1" and doc.shown is True


def test_no_configuration_names(asm: _Mixin) -> None:
    doc = asm.currentModel
    doc.GetConfigurationNames = lambda: None

    assert asm._explode_state()["views_by_configuration"] == {}
    assert asm._explode_state()["views"] == []


def test_null_is_a_dispatch_null(monkeypatch: pytest.MonkeyPatch) -> None:
    import sys
    import types

    monkeypatch.setitem(sys.modules, "pythoncom", types.SimpleNamespace(VT_DISPATCH=9))
    client = types.SimpleNamespace(VARIANT=lambda kind, value: ("VARIANT", kind, value))
    monkeypatch.setitem(sys.modules, "win32com.client", client)
    monkeypatch.setitem(sys.modules, "win32com", types.SimpleNamespace(client=client))

    assert ev._null() == ("VARIANT", 9, None)


def test_moved_names() -> None:
    assert ev.moved_names(
        {"a": [0.0, 0.0, 0.001], "b": [0.0, 5.0, 0.0], "c": None}
    ) == ["b"]


@pytest.mark.asyncio
async def test_auto_explode(asm: _Mixin) -> None:
    doc = asm.currentModel

    done = await asm.auto_explode()
    again = await asm.auto_explode()

    assert done.data["moved"] == ["b-1"]
    assert done.data["moved_mm"] == {"a-1": [0.0, 0.0, 0.0], "b-1": [0.0, 0.0, 33.0]}
    assert done.data["exploded"] is True and doc.shown is True
    assert [s["name"] for s in done.data["steps"]] == ["Chain1"]
    assert "already has explode steps" in (again.error or "")


@pytest.mark.asyncio
async def test_auto_explode_that_does_nothing(asm: _Mixin) -> None:
    asm.currentModel.auto_ok = False

    result = await asm.auto_explode()

    assert "did not explode the assembly" in (result.error or "")
