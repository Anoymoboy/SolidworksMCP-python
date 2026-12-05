"""Section, detail and projected views (``drawing_views``), pure and over fake COM.

The fakes follow the 2026-12-05 probe (com-api-pitfalls #60): a view maps
model points through ``ModelToViewTransform`` (``t + scale * (p . R)``); a
section needs a sketch line in the active parent, a detail a sketch circle,
a projection the parent selected; each adds one view to the sheet.
"""

from __future__ import annotations

from typing import Any

import pytest

from solidworks_mcp.adapters.base import AdapterResult, AdapterResultStatus
from solidworks_mcp.adapters.solidworks import drawing_views as dv
from solidworks_mcp.adapters.solidworks import io

#: A front view at 2:1 with the plate's origin at sheet (90, 110) mm.
FRONT_XFORM = [1, 0, 0, 0, 1, 0, 0, 0, 1, 0.09, 0.11, -0.01, 2.0, 0, 0, 0]

# ---- pure helpers ------------------------------------------------------------------


def test_inputs() -> None:
    assert dv.view_name(" Drawing View1 ") == "Drawing View1"
    for bad in ("", " ", None, 3):
        with pytest.raises(ValueError, match="parent must be a drawing view's name"):
            dv.view_name(bad, "parent")
    assert dv.point_mm((1, 2.5, 3), "p") == [1.0, 2.5, 3.0]
    for bad in ([1, 2], [1, 2, "3"], [True, 0, 0], "1,2,3", None):
        with pytest.raises(ValueError, match="through_mm must be a model point"):
            dv.point_mm(bad, "through_mm")
    assert dv.sheet_point(None) is None
    assert dv.sheet_point([1, 2]) == [1.0, 2.0]
    for bad in ([1], [1, 2, 3], ["a", 2], [False, 1]):
        with pytest.raises(ValueError, match="position_mm must be a sheet position"):
            dv.sheet_point(bad)
    assert dv.choice(" Right ", dv.SIDES, "side") == "right"
    with pytest.raises(ValueError, match="side must be one of: left, right"):
        dv.choice("up", dv.SIDES, "side")


def test_scales() -> None:
    assert dv.parse_scale("2:1") == (2.0, 1.0)
    assert dv.parse_scale(" 1 : 2 ") == (1.0, 2.0)
    assert dv.parse_scale(4) == (4.0, 1.0)
    assert dv.parse_scale(0.5) == (1.0, 2.0)
    for bad in ("x:1", "two", None, True, 0):
        with pytest.raises(ValueError, match="scale must be a ratio"):
            dv.parse_scale(bad)
    with pytest.raises(ValueError, match="scale must be positive"):
        dv.parse_scale("-1:2")
    assert dv.scale_text(2.0, 1.0) == "2:1"
    assert dv.scale_text(1.0, 2.5) == "1:2.5"


def test_geometry() -> None:
    assert dv.to_sheet(FRONT_XFORM, [0, 0, 0]) == [90.0, 110.0]
    assert dv.to_sheet(FRONT_XFORM, [60, 40, 10]) == [210.0, 190.0]
    right = [0, 0, 1, 0, 1, 0, -1, 0, 0, 0.27, 0.11, -0.06, 2.0, 0, 0, 0]
    assert dv.to_sheet(right, [60, 40, 10]) == [250.0, 190.0]
    outline = [85.0, 105.0, 215.0, 195.0]
    assert dv.inside(outline, [150, 150]) and not dv.inside(outline, [80, 150])
    assert dv.section_line(outline, [150, 150], "vertical", False) == (
        [150, 100.0],
        [150, 200.0],
    )
    assert dv.section_line(outline, [150, 150], "horizontal", True) == (
        [220.0, 150],
        [80.0, 150],
    )
    assert dv.beside(outline, "right") == [255.0, 150.0]
    assert dv.beside(outline, "left") == [45.0, 150.0]
    assert dv.beside(outline, "above") == [150.0, 235.0]
    assert dv.beside(outline, "below") == [150.0, 65.0]


def test_labels_and_messages() -> None:
    names = [
        "Drawing View1",
        "Section View A-A",
        "Detail View B (2 : 1)",
        "Detail View ",
    ]
    assert dv.used_labels(names) == {"A", "B"}
    assert dv.next_label(names) == "C"
    taken = [f"Section View {chr(c)}-x" for c in range(ord("A"), ord("Z") + 1)]
    assert dv.next_label(taken) == "AA"
    assert dv.next_label(["Section View H-H"] + taken[:7]) == "J"  # I is skipped
    assert "it has: V1, V2. Use analyze_drawing_views" in dv.unknown_view(
        "X", ["V1", "V2"]
    )
    assert "it has: none" in dv.unknown_view("X", [])
    assert dv.outside_message([1.0, 2.0, 3.0], "V1", [4.5, 6]) == (
        "The point [1.0, 2.0, 3.0] mm maps to (4.5, 6) mm on the sheet, outside view "
        "'V1': give a point on the model shown in that view."
    )


def test_describe() -> None:
    raw = {
        "name": "Section View A-A",
        "type": 2,
        "orientation": "",
        "scale_ratio": [2.0, 1.0],
        "scale_decimal": 2.0,
        "parent": "Drawing View1",
        "model": "plate.SLDPRT",
        "outline_mm": [10.0, 20.0, 30.0, 60.0],
    }
    assert dv.describe(raw) == {
        "name": "Section View A-A",
        "type": "section",
        "orientation": None,
        "scale": "2:1",
        "scale_decimal": 2.0,
        "parent": "Drawing View1",
        "model": "plate.SLDPRT",
        "position_mm": [20.0, 40.0],
        "outline_mm": [10.0, 20.0, 30.0, 60.0],
    }
    bare = dv.describe({"type": 42})
    assert bare["type"] == "type 42" and bare["scale"] is None
    assert bare["position_mm"] is None


# ---- fake COM ----------------------------------------------------------------------


class _Xform:
    def __init__(self, data: list[float] | None) -> None:
        self.ArrayData = data


class _View:
    def __init__(
        self,
        name: str,
        kind: int,
        outline_m: list[float] | None,
        parent: _View | None = None,
        xform: list[float] | None = FRONT_XFORM,
    ) -> None:
        self.Name = name
        self.Type = kind
        self.ScaleRatio = (2.0, 1.0)
        self.ScaleDecimal = 2.0
        self.ModelToViewTransform = _Xform(xform)
        self._outline = outline_m
        self._parent = parent

    def GetName2(self) -> str:  # noqa: N802
        return self.Name

    def GetOutline(self) -> Any:  # noqa: N802
        return self._outline

    def GetOrientationName(self) -> str:  # noqa: N802
        return "*Front" if self.Type == 7 else ""

    def GetReferencedModelName(self) -> str:  # noqa: N802
        return "plate.SLDPRT"

    def GetBaseView(self) -> Any:  # noqa: N802
        return self._parent


class _Segment:
    def __init__(self, doc: _Drawing) -> None:
        self.doc = doc

    def Select4(self, append: bool, data: Any) -> bool:  # noqa: N802
        self.doc.calls.append("select segment")
        return self.doc.segment_selectable


class _Sketch:
    def __init__(self, doc: _Drawing) -> None:
        self.doc = doc

    def CreateLine(self, *args: float) -> Any:  # noqa: N802
        self.doc.calls.append(("line", [round(a * 1000, 3) for a in args]))
        return None if self.doc.no_sketch else _Segment(self.doc)

    def CreateCircleByRadius(self, x: float, y: float, z: float, r: float) -> Any:  # noqa: N802
        self.doc.calls.append(
            ("circle", round(x * 1000, 3), round(y * 1000, 3), round(r * 1000, 3))
        )
        return None if self.doc.no_sketch else _Segment(self.doc)


class _Ext:
    def __init__(self, doc: _Drawing) -> None:
        self.doc = doc

    def SelectByID2(self, name: str, kind: str, *rest: Any) -> bool:  # noqa: N802
        self.doc.calls.append(("select", name, kind))
        self.doc.selected = name
        return True


class _Drawing:
    def __init__(self) -> None:
        self.front = _View("Drawing View1", 7, [0.0857, 0.1057, 0.2143, 0.1943])
        self.views: list[_View] = [self.front]
        self.active: str | None = None
        self.selected: str | None = None
        self.calls: list[Any] = []
        self.refuse = False
        self.no_sketch = False
        self.segment_selectable = True
        self.activate_ok = True
        self.SketchManager = _Sketch(self)
        self.Extension = _Ext(self)

    def _parent(self) -> _View:
        return next(v for v in self.views if v.Name == self.active)

    def _add(self, name: str, kind: int, x: float, y: float) -> Any:
        if self.refuse:
            return None
        view = _View(
            name, kind, [x - 0.015, y - 0.045, x + 0.015, y + 0.045], self._parent()
        )
        self.views.append(view)
        return view

    def ActivateView(self, name: str) -> bool:  # noqa: N802
        self.calls.append(("activate", name))
        self.active = name
        return self.activate_ok

    def CreateSectionViewAt5(self, x, y, z, label, options, excluded, depth):  # noqa: N802, ANN001, ANN201
        self.calls.append(("section", round(x * 1000, 3), round(y * 1000, 3), label))
        return self._add(f"Section View {label}-{label}", 2, x, y)

    def CreateDetailViewAt4(self, x, y, z, style, s1, s2, label, *rest):  # noqa: N802, ANN001, ANN201
        self.calls.append(
            ("detail", round(x * 1000, 3), round(y * 1000, 3), s1, s2, label)
        )
        return self._add(f"Detail View {label} ({s1:g} : {s2:g})", 3, x, y)

    def CreateUnfoldedViewAt3(self, x, y, z, not_aligned):  # noqa: N802, ANN001, ANN201
        self.calls.append(
            ("projected", round(x * 1000, 3), round(y * 1000, 3), self.selected)
        )
        if self.selected is None:
            return None
        return self._add(f"Drawing View{len(self.views) + 1}", 4, x, y)

    def ClearSelection2(self, all_: bool) -> None:  # noqa: N802
        self.selected = None

    def EditDelete(self) -> None:  # noqa: N802
        self.calls.append("delete")


class _Mixin(dv.SolidWorksDrawingViewsMixin):
    def __init__(self) -> None:
        self.currentModel = _Drawing()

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
def sheet(monkeypatch: pytest.MonkeyPatch) -> _Mixin:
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
    return _Mixin()


@pytest.mark.asyncio
async def test_section_through_the_hole(sheet: _Mixin) -> None:
    doc = sheet.currentModel

    result = await sheet.create_section_view("drawing view1", [30, 20, 5])

    assert result.data["name"] == "Section View A-A"
    assert result.data["type"] == "section" and result.data["parent"] == "Drawing View1"
    assert result.data["views"] == ["Drawing View1", "Section View A-A"]
    assert ("line", [150.0, 100.7, 0.0, 150.0, 199.3, 0.0]) in doc.calls
    assert ("section", 254.3, 150.0, "A") in doc.calls  # right of the parent
    assert ("activate", "Drawing View1") in doc.calls


@pytest.mark.asyncio
async def test_section_options(sheet: _Mixin) -> None:
    doc = sheet.currentModel

    result = await sheet.create_section_view(
        "Drawing View1", [30, 20, 5], "horizontal", "K", True, [100, 50]
    )

    assert result.data["name"] == "Section View K-K"
    assert ("line", [219.3, 150.0, 0.0, 80.7, 150.0, 0.0]) in doc.calls
    assert ("section", 100.0, 50.0, "K") in doc.calls


@pytest.mark.asyncio
async def test_section_refusals(sheet: _Mixin) -> None:
    doc = sheet.currentModel

    bad_view = await sheet.create_section_view("", [0, 0, 0])
    bad_point = await sheet.create_section_view("Drawing View1", [0, 0])
    bad_way = await sheet.create_section_view("Drawing View1", [0, 0, 0], "diagonal")
    unknown = await sheet.create_section_view("Nope", [30, 20, 5])
    outside = await sheet.create_section_view("Drawing View1", [-20, 20, 5])
    doc.no_sketch = True
    no_line = await sheet.create_section_view("Drawing View1", [30, 20, 5])
    doc.no_sketch = False
    doc.refuse = True
    refused = await sheet.create_section_view("Drawing View1", [30, 20, 5])

    assert "view must be a drawing view's name" in (bad_view.error or "")
    assert "through_mm must be a model point" in (bad_point.error or "")
    assert "direction must be one of" in (bad_way.error or "")
    assert (unknown.error or "").startswith("No view named 'Nope' on the sheet")
    assert "maps to (50, 150) mm on the sheet, outside view" in (outside.error or "")
    assert no_line.error == "SOLIDWORKS did not sketch the section line."
    assert refused.error == (
        "SOLIDWORKS did not add the section view; the sheet has: Drawing View1."
    )
    assert doc.calls[-2:] == ["select segment", "delete"]  # the line removed


@pytest.mark.asyncio
async def test_detail_view(sheet: _Mixin) -> None:
    doc = sheet.currentModel

    default = await sheet.create_detail_view("Drawing View1", [30, 20, 10], 8)
    scaled = await sheet.create_detail_view(
        "Drawing View1", [35, 20, 10], 5, "4:1", "M", [300, 60]
    )

    assert default.data["type"] == "detail"
    assert ("circle", 150.0, 150.0, 16.0) in doc.calls  # 8 mm at the parent's 2:1
    assert ("detail", 254.3, 150.0, 4.0, 1.0, "A") in doc.calls  # twice the parent
    assert scaled.data["name"] == "Detail View M (4 : 1)"
    assert ("detail", 300.0, 60.0, 4.0, 1.0, "M") in doc.calls


@pytest.mark.asyncio
async def test_detail_refusals(sheet: _Mixin) -> None:
    doc = sheet.currentModel

    bad_radius = await sheet.create_detail_view("Drawing View1", [30, 20, 10], 0)
    bool_radius = await sheet.create_detail_view("Drawing View1", [30, 20, 10], True)
    bad_scale = await sheet.create_detail_view("Drawing View1", [30, 20, 10], 5, "x")
    outside = await sheet.create_detail_view("Drawing View1", [30, 90, 10], 5)
    doc.no_sketch = True
    no_circle = await sheet.create_detail_view("Drawing View1", [30, 20, 10], 5)
    doc.no_sketch = False
    doc.refuse = True
    doc.segment_selectable = False
    refused = await sheet.create_detail_view("Drawing View1", [30, 20, 10], 5)

    assert "radius_mm must be a positive" in (bad_radius.error or "")
    assert "radius_mm must be a positive" in (bool_radius.error or "")
    assert "scale must be a ratio" in (bad_scale.error or "")
    assert "outside view 'Drawing View1'" in (outside.error or "")
    assert no_circle.error == "SOLIDWORKS did not sketch the detail circle."
    assert "did not add the detail view" in (refused.error or "")
    assert doc.calls[-1] == "select segment"  # could not select it: nothing deleted


@pytest.mark.asyncio
async def test_projected_views(sheet: _Mixin) -> None:
    doc = sheet.currentModel

    right = await sheet.create_projected_view("Drawing View1", "right")
    above = await sheet.create_projected_view("Drawing View1", "ABOVE", [150, 260])

    assert right.data["type"] == "projected" and right.data["name"] == "Drawing View2"
    assert ("projected", 254.3, 150.0, "Drawing View1") in doc.calls
    assert above.data["name"] == "Drawing View3"
    assert ("projected", 150.0, 260.0, "Drawing View1") in doc.calls
    assert doc.selected is None  # the selection is cleared after


@pytest.mark.asyncio
async def test_projected_refusals(
    sheet: _Mixin, monkeypatch: pytest.MonkeyPatch
) -> None:
    doc = sheet.currentModel

    bad_side = await sheet.create_projected_view("Drawing View1", "up")
    bad_position = await sheet.create_projected_view("Drawing View1", "left", [1])
    doc.activate_ok = False
    inactive = await sheet.create_projected_view("Drawing View1", "left")
    doc.activate_ok = True
    monkeypatch.setattr(_Ext, "SelectByID2", lambda self, *a: False)
    unselected = await sheet.create_projected_view("Drawing View1", "left")

    assert "side must be one of" in (bad_side.error or "")
    assert "position_mm must be a sheet position" in (bad_position.error or "")
    assert inactive.error == "SOLIDWORKS did not activate view 'Drawing View1'."
    assert "did not add the projected view" in (unselected.error or "")


@pytest.mark.asyncio
async def test_views_need_an_outline_and_a_transform(sheet: _Mixin) -> None:
    doc = sheet.currentModel
    doc.front._outline = None
    no_outline = await sheet.create_projected_view("Drawing View1", "left")
    doc.front._outline = [0.0857, 0.1057, 0.2143, 0.1943]
    doc.front.ModelToViewTransform = _Xform([1, 0])
    no_xform = await sheet.create_section_view("Drawing View1", [30, 20, 5])

    assert no_outline.error == "SOLIDWORKS gave no outline for view 'Drawing View1'."
    assert no_xform.error == "SOLIDWORKS gave no model transform for the view."


@pytest.mark.asyncio
async def test_analyze_views(sheet: _Mixin) -> None:
    await sheet.create_section_view("Drawing View1", [30, 20, 5])

    result = await sheet.analyze_drawing_views()

    assert result.data["count"] == 2
    front, section = result.data["views"]
    assert front["type"] == "model" and front["orientation"] == "*Front"
    assert front["parent"] is None and front["scale"] == "2:1"
    assert front["outline_mm"] == [85.7, 105.7, 214.3, 194.3]
    assert section["parent"] == "Drawing View1"


@pytest.mark.asyncio
async def test_views_need_a_drawing(
    sheet: _Mixin, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(io, "_doc_type", lambda adapter: 1)
    part = await sheet.analyze_drawing_views()
    sheet.currentModel = None
    nothing = await sheet.create_projected_view("Drawing View1", "left")

    assert "requires an active drawing document" in (part.error or "")
    assert nothing.error == "No active model"


def test_null_is_a_dispatch_null(monkeypatch: pytest.MonkeyPatch) -> None:
    import sys
    import types

    made: list[Any] = []
    monkeypatch.setitem(sys.modules, "pythoncom", types.SimpleNamespace(VT_DISPATCH=9))
    fake_client = types.SimpleNamespace(
        VARIANT=lambda kind, value: made.append((kind, value)) or "null"
    )
    monkeypatch.setitem(
        sys.modules, "win32com", types.SimpleNamespace(client=fake_client)
    )
    monkeypatch.setitem(sys.modules, "win32com.client", fake_client)

    assert dv._null() == "null"
    assert made == [(9, None)]
