"""Break views, cropped views and centerlines (``drawing_breaks``).

The fakes follow the 2026-12-06 probes (com-api-pitfalls #92) on the
drawing-view fakes of ``test_drawing_views``: ``InsertBreak3`` takes sheet
metres from the view's ``Position`` and ``BreakView`` shortens the outline;
``Crop2`` crops a selected sketch circle; ``InsertCenterLine2`` adds to
``GetCenterLineCount``.
"""

from __future__ import annotations

from typing import Any

import pytest

from solidworks_mcp.adapters.solidworks import drawing_breaks as db
from solidworks_mcp.adapters.solidworks import drawing_views as dv
from tests.solidworks_mcp.adapters.solidworks import test_drawing_views as tv
from tests.solidworks_mcp.adapters.solidworks.test_drawing_views import (  # noqa: F401
    sheet,
)

# ---- pure helpers ------------------------------------------------------------------


def test_requests() -> None:
    made = db.break_request(" V1 ", [50, 10, 10], [150, 10, 10], "Horizontal", "Jagged")
    assert made == {
        "view": "V1",
        "from": [50.0, 10.0, 10.0],
        "to": [150.0, 10.0, 10.0],
        "direction": "horizontal",
        "style": "jagged",
    }
    assert db.crop_request("V2", [20, 10, 10], 15) == {
        "view": "V2",
        "center": [20.0, 10.0, 10.0],
        "radius_mm": 15.0,
    }
    for fn, args, message in (
        (db.break_request, ("", [0, 0, 0], [1, 0, 0], "vertical", "zigzag"), "view"),
        (db.break_request, ("V", [0, 0], [1, 0, 0], "vertical", "zigzag"), "from_mm"),
        (db.break_request, ("V", [0, 0, 0], [1, 0, 0], "up", "zigzag"), "direction"),
        (db.break_request, ("V", [0, 0, 0], [1, 0, 0], "vertical", "wavy"), "style"),
        (db.crop_request, ("V", [0, 0, 0], 0), "radius_mm"),
        (db.crop_request, ("V", [0, 0, 0], True), "radius_mm"),
    ):
        with pytest.raises(ValueError, match=message):
            fn(*args)


def test_break_positions() -> None:
    assert db.break_positions([200, 5], [100, 5], [150, 200], "vertical") == (
        -0.05,
        0.05,
    )
    assert db.break_positions([0, 120], [0, 180], [10, 150], "horizontal") == (
        -0.03,
        0.03,
    )
    with pytest.raises(ValueError, match="same x in the view"):
        db.break_positions([100, 5], [100, 50], [150, 200], "vertical")
    with pytest.raises(ValueError, match="same y in the view"):
        db.break_positions([100, 5], [150, 5], [150, 200], "horizontal")


# ---- fake COM ----------------------------------------------------------------------


class _View(tv._View):
    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.Position = (0.15, 0.15)
        self.broken = self.cropped = False
        self.lines: list[tuple[Any, ...]] = []
        self.centerlines = 0
        self.no_break = self.no_crop = self.stuck_break = False
        self.crop_code = 1

    def InsertBreak3(self, *args: Any) -> Any:  # noqa: N802
        self.lines.append(args)
        return None if self.no_break else object()

    def IsBroken(self) -> bool:  # noqa: N802
        return self.broken

    def Crop2(self, jagged: bool, no_outline: bool, intensity: int) -> int:  # noqa: N802
        if not self.no_crop:
            self.cropped = True
        return self.crop_code

    def IsCropped(self) -> bool:  # noqa: N802
        return self.cropped

    def GetCenterLineCount(self) -> int:  # noqa: N802
        return self.centerlines


class _Drawing(tv._Drawing):
    def __init__(self) -> None:
        super().__init__()
        self.front = _View("Drawing View1", 7, [0.0857, 0.1057, 0.2143, 0.1943])
        self.views = [self.front]
        self.select_ok = True
        self.adds_centerline = True

    def BreakView(self) -> None:  # noqa: N802
        view = next(v for v in self.views if v.Name == self.selected)
        if view.stuck_break:
            return
        low, high = view.lines[-1][1:3]
        cut = (high - low) - 0.01
        x0, y0, x1, y1 = view._outline
        view._outline = [x0 + cut / 2, y0, x1 - cut / 2, y1]
        view.broken = True

    def InsertCenterLine2(self) -> Any:  # noqa: N802
        view = next(v for v in self.views if v.Name == self.selected)
        if self.adds_centerline:
            view.centerlines += 1
        return object()


class _Ext(tv._Ext):
    def SelectByID2(self, name: str, kind: str, *rest: Any) -> bool:  # noqa: N802
        super().SelectByID2(name, kind, *rest)
        return self.doc.select_ok


class _Mixin(tv._Mixin, db.SolidWorksDrawingBreaksMixin):
    def __init__(self) -> None:
        self.currentModel = _Drawing()
        self.currentModel.Extension = _Ext(self.currentModel)


@pytest.fixture
def drawing(sheet: tv._Mixin) -> _Mixin:  # noqa: F811
    return _Mixin()


@pytest.mark.asyncio
async def test_a_break(drawing: _Mixin) -> None:
    view = drawing.currentModel.front
    made = await drawing.create_break_view("Drawing View1", [10, 20, 10], [50, 20, 10])

    # 2:1 with the origin at sheet (90, 110): x 10 and 50 are sheet 110 and 190,
    # -40 and +40 mm from the view's centre (150, 150).
    assert view.lines[0] == (2, pytest.approx(-0.04), pytest.approx(0.04), 2, 2, False)
    assert made.data["broken"] and made.data["removed_mm"] == 40.0
    assert made.data["shortened_mm"] == 70.0  # 80 mm of sheet less the 10 mm gap
    assert made.data["style"] == "zigzag"


@pytest.mark.asyncio
async def test_break_refusals(drawing: _Mixin) -> None:
    doc = drawing.currentModel
    view = doc.front
    bad = await drawing.create_break_view("V", [0, 0], [1, 0, 0])
    same = await drawing.create_break_view("Drawing View1", [10, 0, 0], [10, 30, 0])
    unknown = await drawing.create_break_view("Nope", [0, 0, 0], [10, 0, 0])
    view.no_break = True
    refused = await drawing.create_break_view("Drawing View1", [10, 0, 0], [50, 0, 0])
    view.no_break, view.stuck_break = False, True
    unbroken = await drawing.create_break_view("Drawing View1", [10, 0, 0], [50, 0, 0])
    view.stuck_break = False
    doc.select_ok = False
    unselected = await drawing.create_break_view(
        "Drawing View1", [10, 0, 0], [50, 0, 0]
    )
    doc.select_ok = True
    view._outline = None
    no_outline = await drawing.create_break_view(
        "Drawing View1", [10, 0, 0], [50, 0, 0]
    )
    view._outline = [0.0857, 0.1057, 0.2143, 0.1943]
    view.Position = None
    no_position = await drawing.create_break_view(
        "Drawing View1", [10, 0, 0], [50, 0, 0]
    )

    assert "from_mm" in (bad.error or "")
    assert "same x in the view" in (same.error or "")
    assert unknown.error
    assert "did not put break lines" in (refused.error or "")
    assert "did not break the view" in (unbroken.error or "")
    assert "did not select view" in (unselected.error or "")
    assert "gave no outline" in (no_outline.error or "")
    assert "gave no position" in (no_position.error or "")


@pytest.mark.asyncio
async def test_a_break_with_no_outline_after(
    drawing: _Mixin, monkeypatch: pytest.MonkeyPatch
) -> None:
    real = dv.read
    calls = {"n": 0}

    def read(adapter: Any, found: Any) -> dict[str, Any]:
        calls["n"] += 1
        got = real(adapter, found)
        return got if calls["n"] == 1 else {**got, "outline_mm": None}

    monkeypatch.setattr(dv, "read", read)
    made = await drawing.create_break_view("Drawing View1", [10, 0, 0], [50, 0, 0])

    assert made.data["shortened_mm"] is None


@pytest.mark.asyncio
async def test_a_crop(drawing: _Mixin) -> None:
    doc = drawing.currentModel
    made = await drawing.crop_view("Drawing View1", [40, 20, 10], 5)
    again = await drawing.crop_view("Drawing View1", [40, 20, 10], 5)

    # The view sits at sheet (150, 150) at 2:1: the point shows at (170, 150),
    # 20 mm of sheet or 10 mm of the view's sketch from its origin.
    assert ("circle", 10.0, 0.0, 5.0) in doc.calls
    assert made.data == {
        "view": "Drawing View1",
        "cropped": True,
        "center_sheet_mm": [170.0, 150.0],
        "radius_sheet_mm": 10.0,
    }
    assert "already cropped" in (again.error or "")


@pytest.mark.asyncio
async def test_crop_refusals(drawing: _Mixin) -> None:
    doc = drawing.currentModel
    bad = await drawing.crop_view("Drawing View1", [0, 0, 0], -1)
    doc.no_sketch = True
    unsketched = await drawing.crop_view("Drawing View1", [30, 20, 10], 5)
    doc.no_sketch = False
    placed, doc.front.Position = doc.front.Position, None
    nowhere = await drawing.crop_view("Drawing View1", [30, 20, 10], 5)
    doc.front.Position = placed
    doc.front.no_crop, doc.front.crop_code = True, 0
    uncropped = await drawing.crop_view("Drawing View1", [30, 20, 10], 5)

    assert "gave no position for the view" in (nowhere.error or "")
    assert "radius_mm" in (bad.error or "")
    assert "did not sketch the crop circle" in (unsketched.error or "")
    assert "did not crop view 'Drawing View1' (code 0)" in (uncropped.error or "")
    assert "delete" in doc.calls  # the circle is not left behind


@pytest.mark.asyncio
async def test_centerlines(drawing: _Mixin) -> None:
    doc = drawing.currentModel
    made = await drawing.add_centerlines("Drawing View1")
    doc.adds_centerline = False
    none = await drawing.add_centerlines("Drawing View1")
    bad = await drawing.add_centerlines(" ")

    assert made.data == {"view": "Drawing View1", "added": 1, "centerlines": 1}
    assert "added no centerline" in (none.error or "")
    assert "view must be" in (bad.error or "")
