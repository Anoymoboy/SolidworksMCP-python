"""Move, align and scale drawing views (``drawing_layout``), pure and over fake COM.

The fakes follow the 2026-12-05 probe (com-api-pitfalls #74): ``Position``
and ``ScaleRatio`` are written as typed arrays, a projected view stays in
line with its parent, ``AlignWithView(1|3, base)`` lines views up.
"""

from __future__ import annotations

import sys
import types
from typing import Any

import pytest

from solidworks_mcp.adapters.base import AdapterResult, AdapterResultStatus
from solidworks_mcp.adapters.solidworks import drawing_layout as dl
from solidworks_mcp.adapters.solidworks import drawing_views as dv
from solidworks_mcp.adapters.solidworks import io

# ---- pure helpers ------------------------------------------------------------------


def test_scale_request() -> None:
    assert dl.scale_request(" Sheet ") is None
    assert dl.scale_request("2:1") == (2.0, 1.0)
    assert dl.scale_request(0.5) == (1.0, 2.0)
    with pytest.raises(ValueError, match="scale must be"):
        dl.scale_request("big")


def test_centre_and_lines() -> None:
    assert dl.centre({"name": "V", "position_mm": [1.0, 2.0]}) == [1.0, 2.0]
    with pytest.raises(RuntimeError, match="no outline for view 'V'"):
        dl.centre({"name": "V", "position_mm": None})
    assert dl.lined_up("horizontal", [0, 100.0], [50, 100.01])
    assert not dl.lined_up("vertical", [0, 100.0], [50, 100.0])
    assert dl.missed([10.0, 20.0], [10.0, 25.0]) == ["y"]
    assert dl.missed([10.0, 20.0], [10.02, 20.0]) == []


# ---- fake COM ----------------------------------------------------------------------


class _Ole:
    def __init__(self, view: _View) -> None:
        self.view = view

    def GetIDsOfNames(self, name: str) -> str:  # noqa: N802
        return name

    def Invoke(self, name, lcid, flags, ret, arr):  # noqa: N802, ANN001, ANN201
        values = list(arr.value)
        if self.view.sheet.stuck:
            return None
        if name == "Position":
            self.view.place(values[0] * 1000 - 5, values[1] * 1000 - 5)
        else:
            self.view.ratio = values


class _View:
    def __init__(self, sheet: _Sheet, name: str, x: float, y: float) -> None:
        self.sheet, self.name, self.x, self.y = sheet, name, x, y
        self.ratio = [1.0, 1.0]
        self._sheet_scale = True
        self.code = 0
        self.parent: _View | None = None
        self.axis = "horizontal"
        self._oleobj_ = _Ole(self)

    @property
    def UseSheetScale(self) -> bool:  # noqa: N802
        return self._sheet_scale

    @UseSheetScale.setter
    def UseSheetScale(self, value: bool) -> None:  # noqa: N802
        if not self.sheet.stuck:
            self._sheet_scale = value

    @property
    def Position(self) -> Any:  # noqa: N802
        if self.sheet.no_position:
            return None
        return ((self.x + 5) / 1000, (self.y + 5) / 1000)  # origin 5 mm off centre

    def place(self, x: float, y: float) -> None:
        dx, dy = x - self.x, y - self.y
        if self.code == 2 and self.parent is not None:
            if self.axis == "horizontal":
                dy = 0.0
            else:
                dx = 0.0
        self.x, self.y = self.x + dx, self.y + dy
        if self.code == 1:
            for child in self.sheet.views.values():
                if child.parent is self:
                    child.x, child.y = child.x + dx, child.y + dy

    def GetAlignment(self) -> int:  # noqa: N802
        return self.code

    def RemoveAlignment(self) -> None:  # noqa: N802
        if not self.sheet.stuck:
            self.code, self.parent = 0, None

    def AlignWithView(self, kind: int, base: _View) -> bool:  # noqa: N802
        if self.sheet.stuck:
            return False
        self.code, self.parent = 2, base
        self.axis = "horizontal" if kind == 1 else "vertical"
        if kind == 1:
            self.y = base.y
        else:
            self.x = base.x
        return True


class _Sheet:
    def __init__(self) -> None:
        self.stuck = self.no_position = False
        front = _View(self, "Drawing View1", 120.0, 150.0)
        right = _View(self, "Drawing View2", 195.0, 150.0)
        front.code, right.code, right.parent = 1, 2, front
        below = _View(self, "Drawing View3", 120.0, 85.0)
        self.views = {v.name: v for v in (front, right, below)}


def _read(adapter: Any, found: _View) -> dict[str, Any]:
    if found.sheet.no_outline:
        return dv.describe({"name": found.name})
    k = found.ratio[0] / found.ratio[1]
    return dv.describe(
        {
            "name": found.name,
            "type": 4,
            "scale_ratio": found.ratio,
            "scale_decimal": k,
            "outline_mm": [
                found.x - 30 * k,
                found.y - 20 * k,
                found.x + 30 * k,
                found.y + 20 * k,
            ],
        }
    )


class _Mixin(dl.SolidWorksDrawingLayoutMixin):
    def __init__(self) -> None:
        self.currentModel: Any = _Sheet()
        self.currentModel.no_outline = False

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
    monkeypatch.setitem(
        sys.modules,
        "pythoncom",
        types.SimpleNamespace(DISPATCH_PROPERTYPUT=4, VT_ARRAY=0x2000, VT_R8=5),
    )
    client = types.SimpleNamespace(
        VARIANT=lambda kind, value: types.SimpleNamespace(value=value)
    )
    monkeypatch.setitem(sys.modules, "win32com", types.SimpleNamespace(client=client))
    monkeypatch.setitem(sys.modules, "win32com.client", client)
    monkeypatch.setattr(
        "solidworks_mcp.adapters.solidworks.com_utils.flag", lambda *a: None
    )
    monkeypatch.setattr(io, "_doc_type", lambda adapter: 3)

    def find(adapter: Any, name: str) -> _View:
        for key, found in adapter.currentModel.views.items():
            if key.casefold() == name.casefold():
                return found
        raise LookupError(f"No view named {name!r} on the sheet")

    monkeypatch.setattr(dv, "find_view", find)
    monkeypatch.setattr(dv, "read", _read)
    monkeypatch.setattr(dv, "names", lambda adapter: list(adapter.currentModel.views))
    return _Mixin()


@pytest.mark.asyncio
async def test_moving_a_parent_carries_its_projection(sheet: _Mixin) -> None:
    moved = await sheet.move_drawing_view("drawing view1", [100, 160])

    assert moved.data["position_mm"] == [100.0, 160.0]
    assert moved.data["alignment"] == "parent" and moved.data["held_by_alignment"] == []
    assert moved.data["views"]["Drawing View2"] == [175.0, 160.0]


@pytest.mark.asyncio
async def test_a_projected_view_stays_in_line_unless_freed(sheet: _Mixin) -> None:
    held = await sheet.move_drawing_view("Drawing View2", [230, 100])
    freed = await sheet.move_drawing_view("Drawing View2", [230, 100], True)

    assert held.data["position_mm"] == [230.0, 150.0]
    assert held.data["held_by_alignment"] == ["y"]
    assert freed.data["position_mm"] == [230.0, 100.0]
    assert freed.data["alignment"] == "free"


@pytest.mark.asyncio
async def test_align_and_free(sheet: _Mixin) -> None:
    across = await sheet.align_drawing_view(
        "Drawing View3", "Drawing View2", "horizontal"
    )
    down = await sheet.align_drawing_view("Drawing View3", "Drawing View1", "vertical")
    free = await sheet.align_drawing_view("Drawing View3", direction="none")

    assert across.data["position_mm"] == [120.0, 150.0]
    assert across.data["aligned_to"] == "Drawing View2"
    assert down.data["direction"] == "vertical" and down.data["alignment"] == "aligned"
    assert free.data["alignment"] == "free" and free.data["aligned_to"] is None


@pytest.mark.asyncio
async def test_scale(sheet: _Mixin) -> None:
    double = await sheet.set_view_scale("Drawing View3", "2:1")
    back = await sheet.set_view_scale("Drawing View3", "sheet")

    assert double.data["scale"] == "2:1" and double.data["uses_sheet_scale"] is False
    assert back.data["uses_sheet_scale"] is True


@pytest.mark.asyncio
async def test_refusals(sheet: _Mixin) -> None:
    doc = sheet.currentModel

    nowhere = await sheet.move_drawing_view("Drawing View1", None)  # type: ignore[arg-type]
    bad_point = await sheet.move_drawing_view("Drawing View1", [1])
    same = await sheet.align_drawing_view("Drawing View1", "drawing view1")
    way = await sheet.align_drawing_view("Drawing View1", "Drawing View2", "diagonal")
    scale = await sheet.set_view_scale("Drawing View1", "big")
    unknown = await sheet.move_drawing_view("Nope", [1, 2])
    doc.stuck = True
    stuck_move = await sheet.move_drawing_view("Drawing View3", [10, 10])
    doc.views["Drawing View3"].code = 2
    stuck_free = await sheet.align_drawing_view("Drawing View3", direction="none")
    stuck_align = await sheet.align_drawing_view(
        "Drawing View1", "Drawing View3", "horizontal"
    )
    stuck_scale = await sheet.set_view_scale("Drawing View1", 2)
    doc.views["Drawing View1"]._sheet_scale = False
    stuck_sheet = await sheet.set_view_scale("Drawing View1", "sheet")
    doc.stuck, doc.no_position = False, True
    no_position = await sheet.move_drawing_view("Drawing View1", [10, 10])
    doc.no_position, doc.no_outline = False, True
    no_outline = await sheet.move_drawing_view("Drawing View1", [10, 10])

    assert "position_mm must be a sheet point" in (nowhere.error or "")
    assert "position_mm must be a sheet position" in (bad_point.error or "")
    assert "to_view must be another view" in (same.error or "")
    assert "direction must be one of" in (way.error or "")
    assert "scale must be" in (scale.error or "")
    assert "No view named 'Nope'" in (unknown.error or "")
    assert "did not move view 'Drawing View3'" in (stuck_move.error or "")
    assert "did not remove the alignment" in (stuck_free.error or "")
    assert "did not align view 'Drawing View1' horizontally" in (
        stuck_align.error or ""
    )
    assert "did not set view 'Drawing View1' to 2:1" in (stuck_scale.error or "")
    assert "back on the sheet scale" in (stuck_sheet.error or "")
    assert "gave no position for view" in (no_position.error or "")
    assert "no outline for view" in (no_outline.error or "")


def test_unknown_alignment_code(sheet: _Mixin) -> None:
    found = sheet.currentModel.views["Drawing View1"]
    found.code = 7

    assert dl.state(sheet, found)["alignment"] == "7"
