"""Mock-adapter parity for moving, aligning and scaling drawing views."""

from __future__ import annotations

import pytest

from solidworks_mcp.adapters.mock_adapter import MockSolidWorksAdapter


async def _drawing() -> MockSolidWorksAdapter:
    adapter = MockSolidWorksAdapter({})
    await adapter.connect()
    await adapter.create_drawing()
    await adapter.create_drawing_view(
        {
            "model_path": "plate.SLDPRT",
            "orientation": "front",
            "position_x": 120,
            "position_y": 150,
        }
    )
    await adapter.create_projected_view("Drawing View1", "below")
    return adapter


@pytest.mark.asyncio
async def test_move_align_scale() -> None:
    adapter = await _drawing()

    moved = await adapter.move_drawing_view("drawing view2", [250, 60])
    across = await adapter.align_drawing_view("Drawing View2", "Drawing View1")
    down = await adapter.align_drawing_view(
        "Drawing View2", "Drawing View1", "vertical"
    )
    free = await adapter.align_drawing_view("Drawing View2", direction="none")
    double = await adapter.set_view_scale("Drawing View2", "2:1")
    sheet = await adapter.set_view_scale("Drawing View2", "sheet")

    assert moved.data["position_mm"] == [250.0, 60.0]
    assert moved.data["views"]["Drawing View2"] == [250.0, 60.0]
    assert across.data["position_mm"] == [250.0, 150.0]
    assert down.data["position_mm"] == [120.0, 150.0]
    assert free.data["alignment"] == "free"
    assert double.data["scale"] == "2:1" and double.data["uses_sheet_scale"] is False
    assert sheet.data["scale"] == "1:1" and sheet.data["uses_sheet_scale"] is True


@pytest.mark.asyncio
async def test_refusals() -> None:
    adapter = await _drawing()

    nowhere = await adapter.move_drawing_view("Drawing View1", None)  # type: ignore[arg-type]
    unknown = await adapter.move_drawing_view("Nope", [1, 2])
    same = await adapter.align_drawing_view("Drawing View1", "drawing view1")
    base = await adapter.align_drawing_view("Drawing View1", "Nope")
    first = await adapter.align_drawing_view("Nope", "Drawing View1")
    scale = await adapter.set_view_scale("Drawing View1", "big")
    lost = await adapter.set_view_scale("Nope", 2)
    part = MockSolidWorksAdapter({})
    await part.connect()
    await part.create_part()
    wrong = await part.move_drawing_view("Drawing View1", [1, 2])

    assert "position_mm must be a sheet point" in (nowhere.error or "")
    assert "No view named 'Nope'" in (unknown.error or "")
    assert "to_view must be another view" in (same.error or "")
    assert "No view named 'Nope'" in (base.error or "")
    assert "No view named 'Nope'" in (first.error or "")
    assert "scale must be" in (scale.error or "")
    assert "No view named 'Nope'" in (lost.error or "")
    assert wrong.error
