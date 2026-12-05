"""Mock-adapter parity for the sheet setup, title block and annotations."""

from __future__ import annotations

import pytest

from solidworks_mcp.adapters.mock_adapter import MockSolidWorksAdapter


async def _drawing() -> MockSolidWorksAdapter:
    adapter = MockSolidWorksAdapter({})
    await adapter.connect()
    await adapter.create_drawing()
    await adapter.create_drawing_view(
        {"model_path": "plate.SLDPRT", "orientation": "front"}
    )
    return adapter


@pytest.mark.asyncio
async def test_sheet_setups() -> None:
    adapter = await _drawing()

    a3 = await adapter.update_sheet_format("A3", scale="1:2", projection="first")
    custom = await adapter.update_sheet_format("custom", 500, 300)
    filed = await adapter.update_sheet_format(format_file="C:/formats/own.slddrt")
    bad = await adapter.update_sheet_format("A9")

    assert (a3.data["paper_size"], a3.data["width_mm"], a3.data["scale"]) == (
        "A3",
        420.0,
        "1:2",
    )
    assert a3.data["projection"] == "first" and a3.data["previous"]["scale"] == "2:1"
    assert (custom.data["paper_size"], custom.data["height_mm"]) == ("custom", 300.0)
    assert filed.data["format_file"] == "C:/formats/own.slddrt"
    assert "paper_size must be one of" in (bad.error or "")


@pytest.mark.asyncio
async def test_title_block_and_annotations() -> None:
    adapter = await _drawing()
    plain = await adapter.update_title_block({"drawn_by": "MS"})
    await adapter.update_sheet_format("A3")
    await adapter.add_note({"text": "BREAK SHARP EDGES"})
    await adapter.add_dimension("Drawing View1", "diameter", [[35, 20, 10]])

    titled = await adapter.update_title_block(
        {"title": "Plate", "drawn_by": "MS", "drawing_number": "D-1"}
    )
    listed = await adapter.analyze_drawing_annotations()
    bad = await adapter.update_title_block({"part_number": "1"})

    assert plain.data["not_shown"] == ["drawn_by"]  # no format yet
    assert titled.data["fields"]["title"]["shown"] == ["Plate"]
    assert titled.data["fields"]["drawn_by"]["shown"] == ["MS"]
    assert titled.data["not_shown"] == ["drawing_number"]
    assert titled.data["model_changed"] == "plate"
    assert listed.data["by_type"] == {"note": 1, "dimension": 1}
    assert listed.data["sheet_format_items"] == 7
    assert "Unknown title block field" in (bad.error or "")


@pytest.mark.asyncio
async def test_a_title_needs_a_view() -> None:
    adapter = MockSolidWorksAdapter({})
    await adapter.connect()
    await adapter.create_drawing()

    result = await adapter.update_title_block({"title": "Plate"})

    assert "has no view of a model" in (result.error or "")


@pytest.mark.asyncio
async def test_sheet_tools_need_a_drawing() -> None:
    adapter = MockSolidWorksAdapter({})
    await adapter.connect()
    await adapter.create_part()

    results = [
        await adapter.update_sheet_format("A3"),
        await adapter.update_title_block({"drawn_by": "MS"}),
        await adapter.analyze_drawing_annotations(),
    ]

    assert all("needs an active drawing document" in (r.error or "") for r in results)
