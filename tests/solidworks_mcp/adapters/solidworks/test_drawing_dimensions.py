"""Drawing dimensions and hole callouts (``drawing_dimensions``), pure and over fake COM.

The fakes follow the 2026-12-05 probe (com-api-pitfalls #60): an edge is
selected at the model point mapped onto the sheet; ``AddDimension2`` makes a
distance from two parallel edges or a diameter from a circle; ``AutoDimension``
adds baseline dimensions; ``AddHoleCallout2`` reads ``<MOD-DIAM>`` and " THRU".
"""

from __future__ import annotations

from typing import Any

import pytest

from solidworks_mcp.adapters.solidworks import drawing_dimensions as dd
from solidworks_mcp.adapters.solidworks import drawing_views as dv
from solidworks_mcp.adapters.solidworks import io
from tests.solidworks_mcp.adapters.solidworks.test_drawing_views import (
    _Drawing,
    _Mixin,
    _View,
    _Xform,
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
    assert dd.nothing_selected([1.0, 2.0, 3.0], "V1", [4, 5.5]) == (
        "The point [1.0, 2.0, 3.0] mm (sheet (4, 5.5) mm) selects nothing in view "
        "'V1': give a point on an edge or vertex the view shows (list_edges)."
    )


# ---- fake COM ----------------------------------------------------------------------

#: The plate seen in the front view: edges and the hole on the sheet (mm).
_EDGES = {(90.0, 150.0), (210.0, 150.0), (150.0, 190.0), (150.0, 110.5), (160.0, 150.0)}


class _Dim:
    def __init__(self, value: float, name: str) -> None:
        self.Value = value
        self.FullName = name
        self.DrivenState = 1


class _Display:
    def __init__(
        self, kind: int, value: float, name: str, prefix: str = "", suffix: str = ""
    ) -> None:
        self.Type2 = kind
        self._dim = _Dim(value, name)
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
        return 12 if index == 1 else self.doc.picked[index - 2]


class _DimExt:
    def __init__(self, doc: _DimDrawing) -> None:
        self.doc = doc

    def SelectByID2(self, name, kind, x, y, z, append, *rest):  # noqa: N802, ANN001, ANN201
        if kind == "DRAWINGVIEW":
            self.doc.calls.append(("select view", name))
            return True
        point = (round(x * 1000, 3), round(y * 1000, 3))
        self.doc.calls.append(("try", point))
        if point in _EDGES:
            if not append:
                self.doc.picked = []
            self.doc.picked.append(1)
            self.doc.points.append(point)
            return True
        return False


class _DimDrawing(_Drawing):
    def __init__(self) -> None:
        super().__init__()
        self.Extension = _DimExt(self)
        self.SelectionManager = _Selection(self)
        self.picked: list[int] = []
        self.points: list[tuple[float, float]] = []
        self.dims: dict[str, list[_Display]] = {"Drawing View1": []}
        self.make_nothing = False
        self.auto_adds = True
        for view in self.views:
            view.GetDisplayDimensions = lambda v=view: tuple(self.dims.get(v.Name, []))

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
        if self.points == [(160.0, 150.0)]:
            return self._add_dim(_Display(6, 10.0, self._name(), "<MOD-DIAM>"))
        (x0, y0), (x1, y1) = self.points
        return self._add_dim(_Display(2, abs(x1 - x0) + abs(y1 - y0), self._name()))

    def ClearSelection2(self, all_: bool) -> None:  # noqa: N802
        super().ClearSelection2(all_)
        self.picked, self.points = [], []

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
        "value": 120.0,
        "units": "mm",
        "text": "120",
        "driven": True,
        "selected": ["edge", "edge"],
        "note": None,
    }
    assert ("dimension", 150.0, 200.0) in doc.calls  # above the plate's box
    assert hole.data["kind"] == "diameter" and hole.data["text"] == "⌀10"
    assert ("dimension", 164.2, 154.2) in doc.calls


@pytest.mark.asyncio
async def test_a_point_off_an_edge_is_nudged(drawing: _DimMixin) -> None:
    doc = drawing.currentModel

    height = await drawing.add_dimension(
        "Drawing View1", "vertical", [[30, 40, 10], [30, 0, 10]]
    )

    assert height.is_success, height.error
    assert ("try", (150.0, 110.0)) in doc.calls and ("try", (150.0, 110.5)) in doc.calls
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
    doc.make_nothing = True
    unmade = await drawing.add_dimension("Drawing View1", "radius", [[35, 20, 10]])

    assert "kind must be one of" in (bad_kind.error or "")
    assert "must be a drawing view's name" in (bad_view.error or "")
    assert "angle dimension needs two points" in (bad_points.error or "")
    assert "offset_mm must be a positive" in (bad_offset.error or "")
    assert (unknown.error or "").startswith("No view named 'Nope'")
    assert (nothing.error or "").startswith(
        "The point [-5.0, 20.0, 10.0] mm (sheet (80, 150) mm) selects nothing"
    )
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
async def test_a_view_without_an_outline(drawing: _DimMixin) -> None:
    drawing.currentModel.front._outline = None

    result = await drawing.add_dimension("Drawing View1", "radius", [[35, 20, 10]])

    assert result.error == "SOLIDWORKS gave no outline for view 'Drawing View1'."


def test_detail_points_are_shifted_to_the_view(drawing: _DimMixin) -> None:
    detail = _View("Detail View B (2 : 1)", 3, [0.26, 0.13, 0.30, 0.17])
    detail.Position = (-0.020, -0.150)
    detail.ModelToViewTransform = _Xform(
        [1, 0, 0, 0, 1, 0, 0, 0, 1, -0.080, -0.190, 0, 2.0, 0, 0, 0]
    )
    info = dv.read(drawing, detail)
    xform = dv.transform(drawing, detail)

    # the circle centre (30, 20) maps to Position, so it lands on the view's centre
    assert dd.sheet_point(drawing, detail, info, xform, [30, 20, 5]) == [280.0, 150.0]
    assert dd.sheet_point(drawing, detail, info, xform, [35, 20, 5]) == [290.0, 150.0]
    detail.Position = None
    assert dd.sheet_point(drawing, detail, info, xform, [30, 20, 5]) == [260.0, 0.0]
    assert dd.geometry_box(drawing, detail, info, xform) == [264.3, 134.3, 295.7, 165.7]
