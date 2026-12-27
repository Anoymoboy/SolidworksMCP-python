"""Sketch trim, extend and convert entities (``sketch_edits``), pure and over fake COM.

The fakes follow the 2026-12-05 probe: trim and extend act on the selected
entity with a sketch point; a closest trim may shorten, split or delete it;
convert adds a face's edges; the sketch is read back with
``GetSketchSegments``.
"""

from __future__ import annotations

import sys
import types
from typing import Any

import pytest

from solidworks_mcp.adapters.base import AdapterResult, AdapterResultStatus
from solidworks_mcp.adapters.solidworks import io
from solidworks_mcp.adapters.solidworks import sketch as sketch_module
from solidworks_mcp.adapters.solidworks import sketch_edits as se

# ---- pure helpers ------------------------------------------------------------------


def test_inputs() -> None:
    assert se.entity_id(" Line_1 ") == "Line_1"
    for bad in ("", None, 3):
        with pytest.raises(ValueError, match="other must be a sketch entity ID"):
            se.entity_id(bad, "other")
    assert se.sketch_point((1, 2.5)) == [1.0, 2.5]
    for bad in ([1], [1, "2"], [True, 1], None):
        with pytest.raises(ValueError, match="point_mm must be a sketch point"):
            se.sketch_point(bad)
    assert se.model_point([1, 2, 3], "p") == [1.0, 2.0, 3.0]
    with pytest.raises(ValueError, match="face_point_mm must be a model point"):
        se.model_point([1, 2], "face_point_mm")
    assert se.trim_mode(" Corner ") == "corner"
    with pytest.raises(ValueError, match="mode must be 'closest' or 'corner'"):
        se.trim_mode("inside")


def test_convert_requests() -> None:
    assert se.convert_request([1, 2, 3], None) == {"face": [1.0, 2.0, 3.0]}
    assert se.convert_request(None, [[1, 2, 3], [4, 5, 6]]) == {
        "edges": [[1.0, 2.0, 3.0], [4.0, 5.0, 6.0]]
    }
    for args in ((None, None), ([1, 2, 3], [[1, 2, 3]])):
        with pytest.raises(ValueError, match="not both"):
            se.convert_request(*args)
    for bad in ([], "x"):
        with pytest.raises(ValueError, match="edge_points_mm must be a list"):
            se.convert_request(None, bad)


def test_segments_and_signatures() -> None:
    line = se.segment(0, 0.03, [[0.0, 0.01], [0.03, 0.01]])
    assert line == {
        "kind": "line",
        "start_mm": [0.0, 10.0],
        "end_mm": [30.0, 10.0],
        "length_mm": 30.0,
    }
    other = se.segment(9, None, None)
    assert other == {
        "kind": "type 9",
        "start_mm": None,
        "end_mm": None,
        "length_mm": None,
    }
    flipped = se.segment(0, 0.03, [[0.03, 0.01], [0.0, 0.01]])
    assert se.signature(line) == se.signature(flipped)
    assert se.signature(other) == ("type 9", (), 0.0)


def _line(x1: float, y1: float, x2: float, y2: float) -> dict[str, Any]:
    length = ((x2 - x1) ** 2 + (y2 - y1) ** 2) ** 0.5
    return {
        "kind": "line",
        "start_mm": [x1, y1],
        "end_mm": [x2, y2],
        "length_mm": length,
    }


def test_on_line() -> None:
    long = _line(0, 10, 60, 10)
    assert se.on_line(long, _line(0, 10, 30, 10))
    assert not se.on_line(long, _line(0, 11, 30, 11))
    assert not se.on_line(long, {**_line(0, 10, 30, 10), "kind": "arc"})
    assert not se.on_line({**long, "start_mm": None}, _line(0, 10, 30, 10))
    assert not se.on_line(_line(5, 5, 5, 5), _line(5, 5, 6, 5))


def test_match() -> None:
    before = {
        "Line_1": _line(0, 10, 60, 10),
        "Line_2": _line(30, -10, 30, 30),
        "Line_3": _line(0, 0, 1, 1),
    }
    after = [
        _line(30, -10, 30, 30),
        _line(0, 10, 30, 10),
        _line(45, 10, 60, 10),
        _line(5, 5, 9, 9),
    ]

    ids, removed = se.match(before, after, ["Line_1", "Line_9"])

    assert ids == ["Line_2", "Line_1", None, None]
    assert removed == ["Line_3"]
    ids, removed = se.match(
        {"Line_1": _line(0, 0, 1, 0)}, [_line(0, 0, 1, 0)], ["Line_1"]
    )
    assert ids == ["Line_1"] and removed == []
    ids, removed = se.match(
        {"Line_1": _line(0, 0, 1, 0)}, [_line(0, 5, 1, 5)], ["Line_1"]
    )
    assert ids == [None] and removed == ["Line_1"]


def test_extra_copies_and_messages() -> None:
    a, b = _line(0, 0, 60, 0), _line(60, 0, 60, 40)
    assert se.extra_copies([a, b], [a, b, _line(0, 40, 0, 0), a]) == [3]
    assert se.extra_copies([], [a, a]) == []
    assert "it has: Line_1, Line_2." in se.unknown_entity("X", ["Line_1", "Line_2"])
    assert "it has: none." in se.unknown_entity("X", [])
    assert se.unchanged("extend").startswith("The extend changed nothing in the sketch")


# ---- fake COM ----------------------------------------------------------------------


class _Point:
    def __init__(self, x: float, y: float) -> None:
        self.X, self.Y = x / 1000, y / 1000


class _Seg:
    def __init__(
        self, sketch: _Sketch, kind: int, ends: tuple[float, float, float, float] | None
    ) -> None:
        self.sketch, self.kind, self.ends = sketch, kind, ends

    def GetType(self) -> int:  # noqa: N802
        return self.kind

    def GetLength(self) -> float:  # noqa: N802
        if not self.ends:
            return 0.0123
        x1, y1, x2, y2 = self.ends
        return ((x2 - x1) ** 2 + (y2 - y1) ** 2) ** 0.5 / 1000

    def GetStartPoint2(self) -> Any:  # noqa: N802
        return None if self.ends is None else _Point(*self.ends[:2])

    def GetEndPoint2(self) -> Any:  # noqa: N802
        return None if self.ends is None else _Point(*self.ends[2:])

    def Select4(self, append: bool, data: Any) -> bool:  # noqa: N802
        self.sketch.selected.append(self)
        return True


class _Sketch:
    def __init__(self) -> None:
        self.segs: list[_Seg] = []
        self.selected: list[_Seg] = []

    def add(self, kind: int, ends: Any) -> _Seg:
        seg = _Seg(self, kind, ends)
        self.segs.append(seg)
        return seg

    def GetSketchSegments(self) -> tuple[_Seg, ...]:  # noqa: N802
        return tuple(self.segs)


class _Manager:
    def __init__(self, sketch: _Sketch | None) -> None:
        self.ActiveSketch = sketch
        self.on_trim: Any = lambda code, x, y: None
        self.on_extend: Any = lambda x, y: None
        self.on_convert: Any = lambda: None
        self.on_corner: Any = lambda what, value: None
        self.calls: list[Any] = []

    def SketchTrim(self, code: int, x: float, y: float, z: float) -> bool:  # noqa: N802
        self.calls.append(("trim", code, round(x * 1000, 3), round(y * 1000, 3)))
        self.on_trim(code, x, y)
        return False  # the probe saw False even when it trimmed

    def SketchExtend(self, x: float, y: float, z: float) -> bool:  # noqa: N802
        self.calls.append(("extend", round(x * 1000, 3), round(y * 1000, 3)))
        self.on_extend(x, y)
        return True

    def SketchUseEdge3(self, chain: bool, inner: bool) -> bool:  # noqa: N802
        self.calls.append(("convert", chain, inner))
        self.on_convert()
        return True

    def CreateFillet(self, radius: float, constrained: int) -> Any:  # noqa: N802
        self.calls.append(("fillet", round(radius * 1000, 3), constrained))
        return self.on_corner("fillet", radius)

    def CreateChamfer(self, kind: int, first: float, rest: float) -> Any:  # noqa: N802
        self.calls.append(("chamfer", kind, round(first * 1000, 3), round(rest, 6)))
        return self.on_corner("chamfer", first)

    def SplitOpenSegment(self, x: float, y: float, z: float) -> Any:  # noqa: N802
        self.calls.append(("split", round(x * 1000, 3), round(y * 1000, 3)))
        return self.on_corner("split", x)


class _Ext:
    def __init__(self, model: _Model) -> None:
        self.model = model

    def SelectByID2(self, name, kind, x, y, z, append, *rest):  # noqa: N802, ANN001, ANN201
        self.model.calls.append(
            (
                "select",
                kind,
                round(x * 1000, 3),
                round(y * 1000, 3),
                round(z * 1000, 3),
                append,
            )
        )
        return self.model.selectable


class _Entity:
    """A model face or edge, flat at one z (mm)."""

    def __init__(self, z: float) -> None:
        self.z = z / 1000
        self.selected: list[bool] = []

    def GetClosestPointOn(self, x: float, y: float, z: float) -> tuple[float, ...]:  # noqa: N802
        return (x, y, self.z, 0.0, 0.0)

    def Select4(self, append: bool, data: Any) -> bool:  # noqa: N802
        self.selected.append(append)
        return True


class _Model:
    def __init__(self, sketch: _Sketch) -> None:
        self.sketch = sketch
        self.calls: list[Any] = []
        self.selectable = True
        self.Extension = _Ext(self)
        self.entities: list[_Entity] = []
        #: What a point pick with SelectByID2 lands on.
        self.in_view: Any = _Entity(0)
        self.SelectionManager = types.SimpleNamespace(
            CreateSelectData=lambda: types.SimpleNamespace(),
            GetSelectedObject6=lambda _index, _mark: self.in_view,
        )

    def GetBodies2(self, _kind: int, _visible: bool) -> list[Any]:  # noqa: N802
        return [
            types.SimpleNamespace(
                GetFaces=lambda: self.entities, GetEdges=lambda: self.entities
            )
        ]

    def ClearSelection2(self, all_: bool) -> None:  # noqa: N802
        self.sketch.selected = []

    def EditDelete(self) -> None:  # noqa: N802
        for seg in self.sketch.selected:
            self.sketch.segs.remove(seg)
        self.calls.append("delete")
        self.sketch.selected = []


class _Adapter(se.SolidWorksSketchEditsMixin):
    def __init__(self) -> None:
        self.sketch = _Sketch()
        self.currentModel = _Model(self.sketch)
        self.currentSketchManager = _Manager(self.sketch)
        self.currentSketch = None
        self._sketch_entities: dict[str, Any] = {}
        self._count = 0

    def line(self, *ends: float) -> str:
        return self._register_sketch_entity("Line", self.sketch.add(0, ends))

    def _register_sketch_entity(self, prefix: str, entity: Any) -> str:
        self._count += 1
        name = f"{prefix}_{self._count}"
        self._sketch_entities[name] = entity
        return name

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


@pytest.fixture
def sk(monkeypatch: pytest.MonkeyPatch) -> _Adapter:
    monkeypatch.setattr(io._sw_type_info, "flagged", lambda obj, name: obj)
    monkeypatch.setattr(
        "solidworks_mcp.adapters.solidworks.com_utils.flag", lambda *a: None
    )
    monkeypatch.setattr(se, "_null", lambda: None)

    def select(adapter: Any, ids: list[str], mark: int) -> None:
        for name in ids:
            adapter._sketch_entities[name].Select4(True, None)

    monkeypatch.setattr(sketch_module, "_select_sketch_entities", select)
    return _Adapter()


@pytest.mark.asyncio
async def test_a_closest_trim_keeps_the_ids(sk: _Adapter) -> None:
    h = sk.line(0, 10, 60, 10)
    v = sk.line(30, -10, 30, 30)
    manager = sk.currentSketchManager

    def trim(code: int, x: float, y: float) -> None:
        assert sk.sketch.selected == [sk._sketch_entities[h]]
        sk._sketch_entities[h].ends = (0, 10, 30, 10)

    manager.on_trim = trim
    result = await sk.sketch_trim(h, [45, 10])

    assert result.data["mode"] == "closest" and result.data["entity"] == h
    assert [(s["id"], s["length_mm"]) for s in result.data["segments"]] == [
        (h, 30.0),
        (v, 40.0),
    ]
    assert result.data["added"] == [] and result.data["removed"] == []
    assert ("trim", 0, 45.0, 10.0) in manager.calls
    assert sk.sketch.selected == []


@pytest.mark.asyncio
async def test_a_split_and_a_deletion(sk: _Adapter) -> None:
    h = sk.line(0, 0, 90, 0)
    sk.line(30, -10, 30, 10)
    sk.line(60, -10, 60, 10)
    manager = sk.currentSketchManager

    def split(code: int, x: float, y: float) -> None:
        sk._sketch_entities[h].ends = (0, 0, 30, 0)
        sk.sketch.add(0, (60, 0, 90, 0))

    manager.on_trim = split
    first = await sk.sketch_trim(h, [45, 0])
    manager.on_trim = lambda code, x, y: sk.sketch.segs.remove(sk._sketch_entities[h])
    second = await sk.sketch_trim(h, [10, 0])

    assert first.data["added"] == ["Line_4"]
    assert second.data["removed"] == [h] and h not in sk._sketch_entities


@pytest.mark.asyncio
async def test_corner_and_extend(sk: _Adapter) -> None:
    a = sk.line(0, 0, 50, 0)
    b = sk.line(60, 5, 60, 40)
    manager = sk.currentSketchManager

    def corner(code: int, x: float, y: float) -> None:
        assert code == 1 and len(sk.sketch.selected) == 2
        sk._sketch_entities[a].ends = (0, 0, 60, 0)
        sk._sketch_entities[b].ends = (60, 0, 60, 40)

    manager.on_trim = corner
    joined = await sk.sketch_trim(a, [55, 2], "corner", b)
    c = sk.line(0, 20, 40, 20)
    manager.on_extend = lambda x, y: setattr(
        sk._sketch_entities[c], "ends", (0, 20, 60, 20)
    )
    extended = await sk.sketch_extend(c, [38, 20])

    assert [(s["id"], s["length_mm"]) for s in joined.data["segments"]] == [
        (a, 60.0),
        (b, 40.0),
    ]
    assert (
        extended.data["entity"] == c
        and extended.data["segments"][2]["length_mm"] == 60.0
    )


@pytest.mark.asyncio
async def test_edit_refusals(sk: _Adapter) -> None:
    h = sk.line(0, 0, 10, 0)

    unchanged = await sk.sketch_trim(h, [5, 0])
    no_extend = await sk.sketch_extend(h, [9, 0])
    unknown = await sk.sketch_trim("Line_9", [5, 0])
    bad_other = await sk.sketch_trim(h, [5, 0], other="Line_2")
    no_other = await sk.sketch_trim(h, [5, 0], "corner")
    bad_point = await sk.sketch_extend(h, [5])
    bad_entity = await sk.sketch_extend(" ", [5, 0])

    assert unchanged.error == se.unchanged("trim")
    assert no_extend.error == se.unchanged("extend")
    assert (
        unknown.error == "No sketch entity 'Line_9' in the open sketch; it has: Line_1."
    )
    assert "other goes with mode 'corner' only" in (bad_other.error or "")
    assert "other must be a sketch entity ID" in (no_other.error or "")
    assert "point_mm must be a sketch point" in (bad_point.error or "")
    assert "entity must be a sketch entity ID" in (bad_entity.error or "")


@pytest.mark.asyncio
async def test_convert_a_face(sk: _Adapter) -> None:
    sk.line(0, 0, 60, 0)
    model = sk.currentModel

    def convert() -> None:
        for ends in ((0, 0, 60, 0), (60, 0, 60, 40), (60, 40, 0, 40), (0, 40, 0, 0)):
            sk.sketch.add(0, ends)

    sk.currentSketchManager.on_convert = convert
    result = await sk.sketch_convert_entities(face_point_mm=[30, 20, 0])

    assert result.data["converted"] == "face" and result.data["skipped_duplicates"] == 1
    assert len(result.data["added"]) == 3 and len(result.data["segments"]) == 4
    assert ("select", "FACE", 30.0, 20.0, 0.0, False) in model.calls
    assert "delete" in model.calls


@pytest.mark.asyncio
async def test_convert_takes_the_hidden_face_at_the_point(sk: _Adapter) -> None:
    """A point pick would take the front face; the back one is asked for."""
    model = sk.currentModel
    front, back = _Entity(6), _Entity(-6)
    model.entities, model.in_view = [front, back], front
    sk.currentSketchManager.on_convert = lambda: sk.sketch.add(0, (0, 0, 5, 0))

    result = await sk.sketch_convert_entities(face_point_mm=[0, 0, -6])

    assert result.is_success, result.error
    assert back.selected == [False] and front.selected == []
    assert not [c for c in model.calls if c[0] == "select"]


@pytest.mark.asyncio
async def test_convert_adds_each_edge_to_the_selection(sk: _Adapter) -> None:
    model = sk.currentModel
    model.entities = [_Entity(6), _Entity(-6)]
    sk.currentSketchManager.on_convert = lambda: sk.sketch.add(0, (0, 0, 5, 0))

    result = await sk.sketch_convert_entities(edge_points_mm=[[1, 0, -6], [2, 0, 6]])

    assert result.is_success, result.error
    assert [e.selected for e in model.entities] == [[True], [False]]


@pytest.mark.asyncio
async def test_convert_refuses_a_pick_that_landed_elsewhere(sk: _Adapter) -> None:
    """On no solid body, and the view pick took a face in front of the point."""
    model = sk.currentModel
    model.in_view = _Entity(6)

    result = await sk.sketch_convert_entities(face_point_mm=[0, 0, -6])

    assert "selects no face" in (result.error or "")
    assert not [c for c in sk.currentSketchManager.calls if c[0] == "convert"]


@pytest.mark.asyncio
async def test_convert_edges_and_refusals(sk: _Adapter) -> None:
    model = sk.currentModel
    sk.currentSketchManager.on_convert = lambda: sk.sketch.add(0, (0, 0, 5, 0))

    edges = await sk.sketch_convert_entities(edge_points_mm=[[1, 0, 0], [2, 0, 0]])
    again = await sk.sketch_convert_entities(edge_points_mm=[[1, 0, 0]])
    sk.currentSketchManager.on_convert = lambda: None
    nothing = await sk.sketch_convert_entities(face_point_mm=[0, 0, 0])
    model.selectable = False
    missed = await sk.sketch_convert_entities(face_point_mm=[0, 0, 0])
    both = await sk.sketch_convert_entities()

    assert edges.data["converted"] == "edge"
    assert ("select", "EDGE", 2.0, 0.0, 0.0, True) in model.calls
    assert (
        again.error
        == "Convert entities added nothing new to the sketch (every edge is already there)."
    )
    assert nothing.error == "Convert entities added nothing new to the sketch."
    assert missed.error == (
        "The point [0.0, 0.0, 0.0] mm selects no face: give a model point on one "
        "(list_faces, list_edges)."
    )
    assert "not both" in (both.error or "")


@pytest.mark.asyncio
async def test_other_segments_and_registry_entries(sk: _Adapter) -> None:
    sk._sketch_entities["Polygon_1"] = (object(), object())
    sk._sketch_entities["Gone"] = None
    sk.sketch.add(1, (10, 0, 0, 10))
    sk.sketch.add(3, None)
    h = sk.line(0, 0, 10, 0)
    sk.currentSketchManager.on_extend = lambda x, y: setattr(
        sk._sketch_entities[h], "ends", (0, 0, 20, 0)
    )

    result = await sk.sketch_extend(h, [9, 0])

    kinds = {s["id"]: s["kind"] for s in result.data["segments"]}
    assert sorted(kinds.values()) == ["arc", "line", "spline"]
    assert "Polygon_1" in sk._sketch_entities


@pytest.mark.asyncio
async def test_a_line_without_ends(sk: _Adapter) -> None:
    h = sk.line(0, 0, 10, 0)
    sk.sketch.segs[0].GetStartPoint2 = lambda: None  # type: ignore[method-assign]

    assert se.describe(sk, sk._sketch_entities[h])["start_mm"] is None


@pytest.mark.asyncio
async def test_needs_a_sketch(sk: _Adapter) -> None:
    h = sk.line(0, 0, 10, 0)
    sk.currentSketchManager.ActiveSketch = None
    no_active = await sk.sketch_extend(h, [9, 0])
    sk.currentSketchManager = None
    no_manager = await sk.sketch_extend(h, [9, 0])
    sk.currentModel = None
    no_model = await sk.sketch_extend(h, [9, 0])

    assert (
        no_active.error
        == "SOLIDWORKS has no active sketch: open one with create_sketch."
    )
    assert no_manager.error == "No active sketch: open one with create_sketch."
    assert no_model.error == "No active model"


def test_null_is_a_dispatch_null(monkeypatch: pytest.MonkeyPatch) -> None:
    made: list[Any] = []
    monkeypatch.setitem(sys.modules, "pythoncom", types.SimpleNamespace(VT_DISPATCH=9))
    client = types.SimpleNamespace(
        VARIANT=lambda kind, value: made.append((kind, value)) or "null"
    )
    monkeypatch.setitem(sys.modules, "win32com", types.SimpleNamespace(client=client))
    monkeypatch.setitem(sys.modules, "win32com.client", client)

    assert se._null() == "null" and made == [(9, None)]


# ---- fillet, chamfer and split (add-sketch-corners) --------------------------------


def test_chamfer_requests_and_advice() -> None:
    import math

    assert se.chamfer_request(10, None, None) == (0, 0.01, math.radians(45))
    assert se.chamfer_request(10, 30, None) == (0, 0.01, math.radians(30))
    assert se.chamfer_request(20, None, 10) == (1, 0.02, 0.01)
    with pytest.raises(ValueError, match="not both"):
        se.chamfer_request(10, 30, 5)
    for bad in (0, 90, True, "45"):
        with pytest.raises(ValueError, match="angle_deg must be between 0 and 90"):
            se.chamfer_request(10, bad, None)
    with pytest.raises(ValueError, match="distance2_mm must be a positive number"):
        se.chamfer_request(10, None, -1)
    assert "radius fits on both" in se.unchanged("fillet")
    assert "distances fit" in se.unchanged("chamfer")
    assert "closed entities can't be split" in se.unchanged("split")
    assert "cut or extended" in se.unchanged("trim")


def _corner(sk: _Adapter) -> tuple[str, str]:
    right = sk.line(60, 0, 60, 40)
    top = sk.line(60, 40, 0, 40)
    return right, top


@pytest.mark.asyncio
async def test_a_fillet_adds_the_arc(sk: _Adapter) -> None:
    right, top = _corner(sk)
    manager = sk.currentSketchManager

    def fillet(what: str, radius: float) -> None:
        assert sk.sketch.selected == [
            sk._sketch_entities[right],
            sk._sketch_entities[top],
        ]
        sk._sketch_entities[right].ends = (60, 0, 60, 30)
        sk._sketch_entities[top].ends = (50, 40, 0, 40)
        sk.sketch.add(1, (60, 30, 50, 40))

    manager.on_corner = fillet
    result = await sk.sketch_fillet(right, top, 10)

    assert ("fillet", 10.0, 1) in manager.calls
    assert result.data["radius_mm"] == 10.0 and result.data["added"] == ["Arc_3"]
    lengths = {s["id"]: s["length_mm"] for s in result.data["segments"]}
    assert lengths[right] == 30.0 and lengths[top] == 50.0


@pytest.mark.asyncio
async def test_a_chamfer_selects_other_first(sk: _Adapter) -> None:
    right, top = _corner(sk)
    manager = sk.currentSketchManager
    picked: list[list[Any]] = []

    def chamfer(what: str, first: float) -> None:
        picked.append(list(sk.sketch.selected))
        cut = len(picked) * 2
        sk._sketch_entities[right].ends = (60, 0, 60, 40 - 10 * cut)
        sk._sketch_entities[top].ends = (60 - 5 * cut, 40, 0, 40)
        sk.sketch.add(0, (60, 40 - 10 * cut, 60 - 5 * cut, 40))

    manager.on_corner = chamfer
    two = await sk.sketch_chamfer(right, top, 20, distance2_mm=10)
    angled = await sk.sketch_chamfer(top, right, 5, angle_deg=30)

    seg = sk._sketch_entities
    assert picked == [[seg[top], seg[right]], [seg[right], seg[top]]]
    assert ("chamfer", 1, 20.0, 0.01) in manager.calls
    assert two.data["distance_mm"] == 20.0 and two.data["distance2_mm"] == 10.0
    assert two.data["angle_deg"] is None and len(two.data["added"]) == 1
    assert angled.data["angle_deg"] == 30.0 and angled.data["distance2_mm"] is None


@pytest.mark.asyncio
async def test_a_split_keeps_the_id_on_one_piece(sk: _Adapter) -> None:
    line = sk.line(0, 0, 60, 0)
    manager = sk.currentSketchManager

    def split(what: str, x: float) -> None:
        sk._sketch_entities[line].ends = (0, 0, 30, 0)
        sk.sketch.add(0, (30, 0, 60, 0))

    manager.on_corner = split
    result = await sk.sketch_split(line, [30, 0])

    assert ("split", 30.0, 0.0) in manager.calls
    assert result.data["point_mm"] == [30.0, 0.0] and result.data["added"] == ["Line_2"]
    assert [s["length_mm"] for s in result.data["segments"]] == [30.0, 30.0]


@pytest.mark.asyncio
async def test_corner_refusals(sk: _Adapter) -> None:
    right, top = _corner(sk)

    errors = [
        await sk.sketch_fillet(right, top, 0),
        await sk.sketch_fillet(right, "", 5),
        await sk.sketch_chamfer(right, top, 10, 30, 5),
        await sk.sketch_split(right, [1]),
        await sk.sketch_fillet(right, "Nope", 5),
        await sk.sketch_fillet(right, top, 5),  # nothing happens in the fake
        await sk.sketch_chamfer(right, top, 5),
        await sk.sketch_split(right, [60, 20]),
    ]

    assert "radius_mm must be a positive number" in (errors[0].error or "")
    assert "other must be a sketch entity ID" in (errors[1].error or "")
    assert "not both" in (errors[2].error or "")
    assert "point_mm must be a sketch point" in (errors[3].error or "")
    assert "No sketch entity 'Nope'" in (errors[4].error or "")
    assert "The fillet changed nothing" in (errors[5].error or "")
    assert "The chamfer changed nothing" in (errors[6].error or "")
    assert "The split changed nothing" in (errors[7].error or "")
