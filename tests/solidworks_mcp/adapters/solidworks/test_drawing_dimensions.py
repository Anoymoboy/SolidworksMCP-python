"""Drawing dimensions and hole callouts (``drawing_dimensions``), pure and over fake COM.

The fakes follow the 2026-12-05 probe (com-api-pitfalls #60): an edge is
selected at the model point mapped onto the sheet; ``AddDimension2`` makes a
distance from two parallel edges or a diameter from a circle; ``AutoDimension``
adds baseline dimensions; ``AddHoleCallout2`` reads ``<MOD-DIAM>`` and " THRU".
"""

from __future__ import annotations

import math
from typing import Any

import pytest

from solidworks_mcp.adapters.solidworks import drawing_dimensions as dd
from solidworks_mcp.adapters.solidworks import drawing_views as dv
from solidworks_mcp.adapters.solidworks import io
from tests.solidworks_mcp.adapters.solidworks.test_drawing_views import (
    _Drawing,
    _Mixin,
    _View,
)

# ---- pure helpers ------------------------------------------------------------------


def test_points_and_offsets() -> None:
    assert dd.points_for("diameter", [[35, 20, 10]]) == [[35.0, 20.0, 10.0]]
    assert dd.points_for("angle", [[0, 0, 0], [1, 1, 1]])[1] == [1.0, 1.0, 1.0]
    with pytest.raises(ValueError, match="A radius dimension needs one point on"):
        dd.points_for("radius", [[0, 0, 0], [1, 1, 1]])
    with pytest.raises(ValueError, match="A horizontal dimension needs two points"):
        dd.points_for("horizontal", "nope")
    with pytest.raises(ValueError, match="points_mm must be a model point"):
        dd.points_for("vertical", [[0, 0], [1, 1, 1]])
    assert dd.offset_value(5) == 5.0
    for bad in (0, -1, True, "5"):
        with pytest.raises(ValueError, match="offset_mm must be a positive"):
            dd.offset_value(bad)


def test_text_position() -> None:
    sheet = [[90.0, 150.0], [210.0, 150.0]]
    box = [90.0, 110.0, 210.0, 190.0]
    assert dd.text_position("horizontal", sheet, box, 10) == [150.0, 200.0]
    assert dd.text_position("vertical", sheet, box, 10) == [80.0, 150.0]
    assert dd.text_position("diameter", [[160.0, 150.0]], box, 10) == [167.0, 157.0]


def test_texts_and_names() -> None:
    assert dd.readable("<MOD-DIAM>") == "⌀"
    assert dd.readable(None) == ""
    assert dd.dimension_text("<MOD-DIAM>", 10.0, " THRU") == "⌀10 THRU"
    assert dd.dimension_text("<MOD-DIAM> 10.00 THRU ALL", 10.0, "") == (
        "⌀ 10.00 THRU ALL"
    )
    assert dd.dimension_text("", None, "") == ""
    assert dd.short_name("RD1@Drawing View1@Draw1.Drawing") == "RD1@Drawing View1"
    assert dd.short_name(None) is None


def test_describe_and_notes() -> None:
    made = dd.describe(
        "V1",
        {
            "type": 3,
            "value": 90.0000001,
            "full_name": "RD2@V1@D.Drawing",
            "driven": 1,
            "prefix": "",
            "suffix": "",
        },
    )
    assert made == {
        "view": "V1",
        "name": "RD2@V1",
        "kind": "angle",
        "value": 90.0,
        "units": "deg",
        "text": "90",
        "driven": True,
    }
    other = dd.describe("V1", {"type": 99})
    assert other["kind"] == "other" and other["value"] is None
    assert dd.kind_note("horizontal", "linear") is None
    assert "made a radius dimension where diameter was asked" in dd.kind_note(
        "diameter", "radius"
    )
    assert dd.nothing_selected([1.0, 2.0, 3.0], "V1", 4.5) == (
        "The point [1.0, 2.0, 3.0] mm is on no edge in view 'V1' (the nearest edge "
        "the view shows is 4.5 mm away): give a point on an edge or vertex the view "
        "shows (list_edges)."
    )
    assert "(the view shows no edges)" in dd.nothing_selected([0.0, 0, 0], "V1", None)
    assert dd.detail_refused("Detail View B (2 : 1)", "Drawing View1") == (
        "Dimensions can't be added in a detail view ('Detail View B (2 : 1)') yet: "
        "SOLIDWORKS lists no edges in it. Dimension the feature in its parent view "
        "('Drawing View1'); the detail shows the same model."
    )


# ---- fake COM ----------------------------------------------------------------------


class _Line:
    """A straight edge of the plate seen in the front view (model mm)."""

    def __init__(self, a: tuple[float, float], b: tuple[float, float]) -> None:
        self.a, self.b = a, b

    def GetClosestPointOn(self, x: float, y: float, z: float) -> tuple[float, ...]:  # noqa: N802
        (ax, ay), (bx, by) = self.a, self.b
        px, py = x * 1000, y * 1000
        t = ((px - ax) * (bx - ax) + (py - ay) * (by - ay)) / (
            (bx - ax) ** 2 + (by - ay) ** 2
        )
        t = min(1.0, max(0.0, t))
        return ((ax + t * (bx - ax)) / 1000, (ay + t * (by - ay)) / 1000, 0.01)


class _Circle:
    def GetClosestPointOn(self, x: float, y: float, z: float) -> tuple[float, ...]:  # noqa: N802
        dx, dy = x * 1000 - 30, y * 1000 - 20
        r = (dx * dx + dy * dy) ** 0.5 or 1.0
        return ((30 + 5 * dx / r) / 1000, (20 + 5 * dy / r) / 1000, 0.01)


class _Broken:
    def GetClosestPointOn(self, *args: float) -> Any:  # noqa: N802
        return None


LEFT, RIGHT = _Line((0, 0), (0, 40)), _Line((60, 0), (60, 40))
BOTTOM, TOP = _Line((0, 0), (60, 0)), _Line((0, 40), (60, 40))
HOLE = _Circle()


class _Dim:
    """``Value`` in document units (``unit_mm`` each), ``SystemValue`` in m or rad."""

    def __init__(self, value: float, name: str, angle: bool = False) -> None:
        self.Value = value
        self.unit_mm = 1.0
        self.angle = angle
        self.FullName = name
        self.DrivenState = 1
        self.codes = [0, 0]
        self.status = 0

    @property
    def SystemValue(self) -> float:  # noqa: N802
        if self.angle:
            return math.radians(self.Value)
        return self.Value * self.unit_mm / 1000.0

    def GetArcEndCondition(self, index: int) -> int:  # noqa: N802
        return self.codes[index - 1]

    def SetArcEndCondition(self, index: int, code: int) -> int:  # noqa: N802
        self.codes[index - 1] = code
        self.Value = {1: 30, 2: 25, 3: 35}[code]
        return self.status


class _Display:
    def __init__(
        self, kind: int, value: float, name: str, prefix: str = "", suffix: str = ""
    ) -> None:
        self.Type2 = kind
        self._dim = _Dim(value, name, kind == 3)
        self._text = {1: prefix, 2: suffix}

    def GetDimension2(self, index: int) -> Any:  # noqa: N802
        return self._dim

    def GetText(self, index: int) -> str:  # noqa: N802
        return self._text[index]


class _Selection:
    def __init__(self, doc: _DimDrawing) -> None:
        self.doc = doc

    def GetSelectedObjectCount2(self, mark: int) -> int:  # noqa: N802
        return len(self.doc.picked) + 1

    def GetSelectedObjectType3(self, index: int, mark: int) -> int:  # noqa: N802
        return 12 if index == 1 else 1


class _DimExt:
    def __init__(self, doc: _DimDrawing) -> None:
        self.doc = doc

    def SelectByID2(self, name, kind, *rest):  # noqa: N802, ANN001, ANN201
        self.doc.calls.append(("select view", name))
        return True


class _DimDrawing(_Drawing):
    def __init__(self) -> None:
        super().__init__()
        self.Extension = _DimExt(self)
        self.SelectionManager = _Selection(self)
        self.picked: list[Any] = []
        self.dims: dict[str, list[_Display]] = {"Drawing View1": []}
        self.edges: Any = (LEFT, RIGHT, BOTTOM, TOP, _Broken(), HOLE)
        self.make_nothing = False
        self.auto_adds = True
        self.select_ok = True
        for view in self.views:
            self.wire(view)

    def wire(self, view: _View) -> None:
        view.GetDisplayDimensions = lambda v=view: tuple(self.dims.get(v.Name, []))
        view.GetVisibleEntities2 = lambda component, kind: self.edges
        view.SelectEntity = self.select_entity

    def select_entity(self, entity: Any, append: bool) -> bool:
        if not append:
            self.picked = []
        self.picked.append(entity)
        return self.select_ok

    def _add_dim(self, display: _Display) -> _Display:
        self.dims.setdefault(self.active or "", []).append(display)
        return display

    def _name(self) -> str:
        return (
            f"RD{sum(len(d) for d in self.dims.values()) + 1}@{self.active}@D.Drawing"
        )

    def AddDimension2(self, x: float, y: float, z: float) -> Any:  # noqa: N802
        self.calls.append(("dimension", round(x * 1000, 3), round(y * 1000, 3)))
        if self.make_nothing:
            return None
        if self.picked == [HOLE]:
            return self._add_dim(_Display(6, 10.0, self._name(), "<MOD-DIAM>"))
        if self.picked == [LEFT, HOLE]:
            display = _Display(2, 30, self._name())
            display._dim.codes = [0, 1]
            return self._add_dim(display)
        a, b = self.picked
        gap = abs(a.a[0] - b.a[0]) + abs(a.a[1] - b.a[1])
        return self._add_dim(_Display(2, gap, self._name()))

    def ClearSelection2(self, all_: bool) -> None:  # noqa: N802
        super().ClearSelection2(all_)
        self.picked = []

    def AutoDimension(self, *args: int) -> int:  # noqa: N802
        self.calls.append(("auto", args))
        if self.auto_adds:
            self._add_dim(_Display(2, 60.0, self._name()))
            self._add_dim(_Display(2, 40.0, self._name()))
        return 1

    def AddHoleCallout2(self, x: float, y: float, z: float) -> Any:  # noqa: N802
        self.calls.append(("callout", round(x * 1000, 3), round(y * 1000, 3)))
        if self.make_nothing:
            return None
        return self._add_dim(_Display(6, 10.0, self._name(), "<MOD-DIAM>", " THRU"))


class _DimMixin(dd.SolidWorksDrawingDimensionsMixin, _Mixin):
    def __init__(self) -> None:
        self.currentModel = _DimDrawing()


@pytest.fixture
def drawing(monkeypatch: pytest.MonkeyPatch) -> _DimMixin:
    monkeypatch.setattr(io._sw_type_info, "flagged", lambda obj, name: obj)
    monkeypatch.setattr(
        "solidworks_mcp.adapters.solidworks.com_utils.flag", lambda *a: None
    )
    monkeypatch.setattr(io, "_doc_type", lambda adapter: 3)
    monkeypatch.setattr(
        io, "_view_names", lambda adapter, drawing: [v.Name for v in drawing.views]
    )
    monkeypatch.setattr(
        io,
        "_resolve_drawing_view",
        lambda adapter, drawing, name: next(
            (v for v in drawing.views if v.Name.lower() == name.lower()), None
        ),
    )
    monkeypatch.setattr(dv, "_null", lambda: None)
    return _DimMixin()


@pytest.mark.asyncio
async def test_width_and_hole_diameter(drawing: _DimMixin) -> None:
    doc = drawing.currentModel

    width = await drawing.add_dimension(
        "drawing view1", "horizontal", [[0, 20, 10], [60, 20, 10]]
    )
    hole = await drawing.add_dimension("Drawing View1", "diameter", [[35, 20, 10]], 6)

    assert width.data == {
        "view": "Drawing View1",
        "name": "RD1@Drawing View1",
        "kind": "linear",
        "value": 60.0,
        "units": "mm",
        "text": "60",
        "driven": True,
        "selected": ["edge", "edge"],
        "note": None,
    }
    assert ("dimension", 150.0, 200.0) in doc.calls  # above the plate's box
    assert hole.data["kind"] == "diameter" and hole.data["text"] == "⌀10"
    assert ("dimension", 164.2, 154.2) in doc.calls


@pytest.mark.asyncio
async def test_height_is_placed_left(drawing: _DimMixin) -> None:
    doc = drawing.currentModel

    height = await drawing.add_dimension(
        "Drawing View1", "vertical", [[30, 40, 10], [30, 0, 10]]
    )

    assert height.data["value"] == 40.0
    assert ("dimension", 80.0, 150.0) in doc.calls  # left of the box


@pytest.mark.asyncio
async def test_dimension_refusals(drawing: _DimMixin) -> None:
    doc = drawing.currentModel

    bad_kind = await drawing.add_dimension("Drawing View1", "slanted", [[0, 0, 0]])
    bad_view = await drawing.add_dimension("", "radius", [[0, 0, 0]])
    bad_points = await drawing.add_dimension("Drawing View1", "angle", [[0, 0, 0]])
    bad_offset = await drawing.add_dimension("Drawing View1", "radius", [[0, 0, 0]], 0)
    unknown = await drawing.add_dimension("Nope", "radius", [[35, 20, 10]])
    nothing = await drawing.add_dimension(
        "Drawing View1", "horizontal", [[0, 20, 10], [-5, 20, 10]]
    )
    doc.select_ok = False
    unselected = await drawing.add_dimension("Drawing View1", "radius", [[35, 20, 10]])
    doc.select_ok = True
    doc.edges = None
    no_edges = await drawing.add_dimension("Drawing View1", "radius", [[35, 20, 10]])
    doc.edges = (HOLE,)
    doc.make_nothing = True
    unmade = await drawing.add_dimension("Drawing View1", "radius", [[35, 20, 10]])

    assert "kind must be one of" in (bad_kind.error or "")
    assert "must be a drawing view's name" in (bad_view.error or "")
    assert "angle dimension needs two points" in (bad_points.error or "")
    assert "offset_mm must be a positive" in (bad_offset.error or "")
    assert (unknown.error or "").startswith("No view named 'Nope'")
    assert (nothing.error or "").startswith(
        "The point [-5.0, 20.0, 10.0] mm is on no edge in view 'Drawing View1' (the "
        "nearest edge the view shows is 5 mm away)"
    )
    assert "on no edge" in (unselected.error or "")
    assert "(the view shows no edges)" in (no_edges.error or "")
    assert doc.picked == []  # the selection is cleared
    assert unmade.error == (
        "SOLIDWORKS made no dimension from what the points selected (edge)."
    )


@pytest.mark.asyncio
async def test_kind_mismatch_is_noted(drawing: _DimMixin) -> None:
    result = await drawing.add_dimension("Drawing View1", "radius", [[35, 20, 10]])

    assert result.data["kind"] == "diameter"
    assert "made a diameter dimension where radius was asked" in result.data["note"]


@pytest.mark.asyncio
async def test_auto_dimension(drawing: _DimMixin) -> None:
    doc = drawing.currentModel
    await drawing.add_dimension("Drawing View1", "diameter", [[35, 20, 10]])

    result = await drawing.auto_dimension_view("Drawing View1", " Chain ")
    doc.auto_adds = False
    nothing = await drawing.auto_dimension_view("Drawing View1")
    bad = await drawing.auto_dimension_view("Drawing View1", "spiral")
    bad_view = await drawing.auto_dimension_view(" ")

    assert result.data["count"] == 2 and result.data["scheme"] == "chain"
    assert [d["value"] for d in result.data["added"]] == [60.0, 40.0]
    assert result.data["dimensions_in_view"] == 3
    assert ("auto", (1, 3, 1, 3, 1)) in doc.calls
    assert ("select view", "Drawing View1") in doc.calls
    assert nothing.error == (
        "SOLIDWORKS added no dimensions to view 'Drawing View1' (AutoDimension status 1)."
    )
    assert "scheme must be one of" in (bad.error or "")
    assert "must be a drawing view's name" in (bad_view.error or "")


@pytest.mark.asyncio
async def test_hole_callout(drawing: _DimMixin) -> None:
    doc = drawing.currentModel

    callout = await drawing.add_hole_callout("Drawing View1", [35, 20, 10])
    bad = await drawing.add_hole_callout("Drawing View1", [35, 20])
    bad_offset = await drawing.add_hole_callout("Drawing View1", [35, 20, 10], -1)
    doc.make_nothing = True
    none = await drawing.add_hole_callout("Drawing View1", [35, 20, 10])

    assert callout.data["text"] == "⌀10 THRU" and callout.data["selected"] == ["edge"]
    assert ("callout", 170.0, 160.0) in doc.calls
    assert "point_mm must be a model point" in (bad.error or "")
    assert "offset_mm must be a positive" in (bad_offset.error or "")
    assert none.error == (
        "SOLIDWORKS made no hole callout: the point must be on a hole's edge (it "
        "selected edge)."
    )


@pytest.mark.asyncio
async def test_analyze_dimensions(drawing: _DimMixin) -> None:
    doc = drawing.currentModel
    await drawing.add_dimension("Drawing View1", "diameter", [[35, 20, 10]])
    doc.views.append(_View("Drawing View2", 4, [0.25, 0.1, 0.27, 0.2]))

    result = await drawing.analyze_drawing_dimensions()

    assert result.data["count"] == 1
    assert result.data["per_view"] == {"Drawing View1": 1, "Drawing View2": 0}
    assert result.data["dimensions"][0]["text"] == "⌀10"


@pytest.mark.asyncio
async def test_an_inch_drawing_still_reports_mm_and_degrees(
    drawing: _DimMixin,
) -> None:
    width = _Display(2, 60 / 25.4, "RD1@Drawing View1@D.Drawing")
    width._dim.unit_mm = 25.4
    angle = _Display(3, 30.0, "RD2@Drawing View1@D.Drawing")
    drawing.currentModel.dims["Drawing View1"] = [width, angle]

    result = await drawing.analyze_drawing_dimensions()

    read = [(d["value"], d["units"], d["text"]) for d in result.data["dimensions"]]
    assert read == [(60.0, "mm", "2.3622"), (30.0, "deg", "30")]


def test_a_dimension_without_a_value_reads_none(drawing: _DimMixin) -> None:
    raw = dd.read_dimension(drawing, object())

    assert (raw["value"], raw["shown"]) == (None, None)


@pytest.mark.asyncio
async def test_a_view_without_an_outline(drawing: _DimMixin) -> None:
    drawing.currentModel.front._outline = None

    result = await drawing.add_dimension("Drawing View1", "radius", [[35, 20, 10]])

    assert result.error == "SOLIDWORKS gave no outline for view 'Drawing View1'."


@pytest.mark.asyncio
async def test_a_detail_view_is_refused(drawing: _DimMixin) -> None:
    doc = drawing.currentModel
    await drawing.create_detail_view(
        "Drawing View1", [30, 20, 10], 8, "2:1", "B", [300, 60]
    )
    doc.views[-1].ref = None

    result = await drawing.add_dimension(
        "Detail View B (2 : 1)", "diameter", [[35, 20, 10]]
    )

    assert (result.error or "").startswith(
        "Dimensions can't be added in a detail view ('Detail View B (2 : 1)') yet"
    )


def test_the_box_falls_back_to_the_outline(drawing: _DimMixin) -> None:
    front = drawing.currentModel.front
    front.ref = None
    info = dv.read(drawing, front)

    assert dd.geometry_box(drawing, front, info, dv.transform(drawing, front)) == [
        90.0,
        110.0,
        210.0,
        190.0,
    ]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("condition", "value"), [(None, 30), ("max", 35), (["center", "min"], 25)]
)
async def test_arc_distance(drawing, condition, value):
    result = await drawing.add_dimension(
        "Drawing View1",
        "horizontal",
        [[0, 20, 10], [35, 20, 10]],
        arc_condition=condition,
    )
    assert result.data["value"] == value
    assert result.data["arc_condition"] == [
        None,
        {25: "min", 30: "center", 35: "max"}[value],
    ]


def test_both_arc_ends_and_refusals(drawing):
    display = _Display(2, 30, "RD1")
    display._dim.codes = [1, 1]
    assert dd.apply_arc_settings(display, ["min", "max"], ["min", "max"]) == [
        "min",
        "max",
    ]
    assert display._dim.codes == [2, 3]
    display._dim.status = -1
    with pytest.raises(RuntimeError, match="Arc condition failed"):
        dd.apply_arc_settings(display, ["center", "center"], "center")
    with pytest.raises(ValueError, match="arc_condition"):
        dd.arc_settings("horizontal", ["min"])
    with pytest.raises(ValueError, match="arc_condition"):
        dd.arc_targets(["max", "center"], [False, True], ["max", "center"])


@pytest.mark.parametrize(
    ("kind", "units"), [(2, "mm"), (3, "deg"), (6, "mm"), (None, None), (0, None)]
)
def test_the_units_of_an_unread_kind_are_unknown(
    kind: int | None, units: str | None
) -> None:
    """A dimension whose type could not be read may be an angle, not a length."""
    assert dd.units_of(kind) == units
    assert dd.describe("V", {"type": kind, "value": 30.0})["units"] == units
