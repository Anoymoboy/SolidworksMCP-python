"""Mock-adapter parity for multi-sheet drawings."""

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
            "position_x": 150,
            "position_y": 150,
        }
    )
    return adapter


@pytest.mark.asyncio
async def test_sheets() -> None:
    adapter = await _drawing()

    listed = await adapter.list_sheets()
    parts = await adapter.add_sheet("Parts", "A4", "1:2", "first")
    view = await adapter.create_drawing_view(
        {
            "model_path": "plate.SLDPRT",
            "orientation": "top",
            "position_x": 100,
            "position_y": 100,
        }
    )
    unnamed = await adapter.add_sheet(paper_size="A3")
    back = await adapter.activate_sheet("sheet1")
    deleted = await adapter.delete_sheet("Parts")
    current_gone = await adapter.delete_sheet("Sheet1")

    assert listed.data["count"] == 1 and listed.data["sheets"][0]["views"] == [
        "Drawing View1"
    ]
    assert (
        parts.data["sheet"]["paper_size"] == "A4" and parts.data["current"] == "Parts"
    )
    assert (
        parts.data["sheet"]["scale"] == "1:2"
        and parts.data["sheet"]["projection"] == "first"
    )
    assert view.is_success
    assert unnamed.data["sheet"]["name"] == "Sheet3"
    assert unnamed.data["sheet"]["paper_size"] == "A3"
    assert back.data["current"] == "Sheet1"
    assert deleted.data["views_removed"] == ["Drawing View2"]
    assert [s["name"] for s in deleted.data["sheets"]] == ["Sheet1", "Sheet3"]
    assert current_gone.data["current"] == "Sheet3"
    assert current_gone.data["sheets"][0]["paper_size"] == "A3"


@pytest.mark.asyncio
async def test_sheet_refusals() -> None:
    adapter = await _drawing()
    part = MockSolidWorksAdapter({})
    await part.connect()
    await part.create_part()

    results = [
        await adapter.add_sheet(""),
        await adapter.add_sheet("SHEET1"),
        await adapter.activate_sheet(" "),
        await adapter.activate_sheet("Nope"),
        await adapter.delete_sheet(""),
        await adapter.delete_sheet("Nope"),
        await adapter.delete_sheet("Sheet1"),
        await part.list_sheets(),
        await part.add_sheet(),
        await part.activate_sheet("Sheet1"),
        await part.delete_sheet("Sheet1"),
    ]

    assert "name must be a sheet's name" in (results[0].error or "")
    assert "already has a sheet named 'SHEET1'" in (results[1].error or "")
    assert "name must be a sheet's name" in (results[2].error or "")
    assert "No sheet named 'Nope'" in (results[3].error or "")
    assert "name must be a sheet's name" in (results[4].error or "")
    assert "No sheet named 'Nope'" in (results[5].error or "")
    assert "keeps at least one sheet" in (results[6].error or "")
    assert all("needs an active drawing" in (r.error or "") for r in results[7:])
