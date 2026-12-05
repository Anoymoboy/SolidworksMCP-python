"""Mock-adapter parity for the drawing completeness check."""

from __future__ import annotations

import pytest

from solidworks_mcp.adapters.mock_adapter import MockSolidWorksAdapter


@pytest.mark.asyncio
async def test_a_drawing_made_complete() -> None:
    adapter = MockSolidWorksAdapter({})
    await adapter.connect()
    await adapter.create_drawing()
    empty = await adapter.validate_drawing_completeness()
    await adapter.create_drawing_view(
        {
            "model_path": "plate.SLDPRT",
            "orientation": "front",
            "position_x": 150,
            "position_y": 150,
        }
    )
    await adapter.create_section_view("Drawing View1", [30, 20, 5])
    await adapter.update_sheet_format("A3")
    lacking = await adapter.validate_drawing_completeness()

    for value in (10, 20, 50):
        adapter._mock_record_dim("Drawing View1", "linear", float(value))
    adapter._mock_record_dim("Section View A-A", "linear", 10.0)
    await adapter.update_title_block(
        {
            "title": "Plate",
            "drawn_by": "MS",
            "date": "2026-12-05",
            "checked_by": "JD",
            "approved_by": "AB",
            "revision": "A",
            "company": "Acme",
        }
    )
    complete = await adapter.validate_drawing_completeness()

    assert empty.data["by_code"] == {"no_views": 1}
    assert lacking.data["by_code"] == {
        "view_without_dimensions": 2,
        "empty_title_field": 7,
        "model_dimension_not_shown": 3,
    }
    assert complete.data["complete"] is True and complete.data["findings"] == []
    assert complete.data["checked"]["views"] == 2


@pytest.mark.asyncio
async def test_completeness_needs_a_drawing() -> None:
    adapter = MockSolidWorksAdapter({})
    await adapter.connect()
    await adapter.create_part()

    result = await adapter.validate_drawing_completeness()

    assert "needs an active drawing document" in (result.error or "")
