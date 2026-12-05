"""Mock-adapter parity for auxiliary views and balloons."""

from __future__ import annotations

import pytest

from solidworks_mcp.adapters.mock_adapter import MockSolidWorksAdapter


async def _drawing(components: int = 0) -> MockSolidWorksAdapter:
    adapter = MockSolidWorksAdapter({})
    await adapter.connect()
    if components:
        await adapter.create_assembly()
        for _ in range(components):
            await adapter.insert_component("plate.SLDPRT", 0, 0, 0)
    await adapter.create_drawing()
    placed = await adapter.create_drawing_view(
        {
            "model_path": "plate.SLDPRT",
            "orientation": "front",
            "position_x": 150,
            "position_y": 150,
        }
    )
    assert placed.is_success
    return adapter


@pytest.mark.asyncio
async def test_auxiliary_views_of_the_plate_edges() -> None:
    adapter = await _drawing()

    right = await adapter.create_auxiliary_view("drawing view1", [60, 20, 10])
    top = await adapter.create_auxiliary_view("Drawing View1", [30, 40.3, 10])
    placed = await adapter.create_auxiliary_view(
        "Drawing View1", [0, 10, 0], "K", True, [40, 260]
    )
    bottom = await adapter.create_auxiliary_view("Drawing View1", [10, 0, 0])

    # box 120..180 x 130..170; reach 30 + 15 spacing + 9.3 half a 10 mm view
    assert right.data["type"] == "auxiliary" and right.data["parent"] == "Drawing View1"
    assert right.data["position_mm"] == [204.3, 150.0]
    assert top.data["position_mm"] == [150.0, 204.3]
    assert placed.data["position_mm"] == [40.0, 260.0]
    assert bottom.data["position_mm"] == [150.0, 95.7]
    assert bottom.data["views"][-1] == "Drawing View5"


@pytest.mark.asyncio
async def test_auxiliary_refusals() -> None:
    adapter = await _drawing()
    await adapter.create_detail_view("Drawing View1", [30, 20, 10], 8)

    results = [
        await adapter.create_auxiliary_view("", [60, 20, 10]),
        await adapter.create_auxiliary_view("Nope", [60, 20, 10]),
        await adapter.create_auxiliary_view("Drawing View1", [30, 20, 10]),
        await adapter.create_auxiliary_view("Drawing View1", [90, 90, 10]),
        await adapter.create_auxiliary_view("Detail View A (2 : 1)", [60, 20, 10]),
    ]

    assert "view must be a drawing view's name" in (results[0].error or "")
    assert "No view named 'Nope'" in (results[1].error or "")
    assert "is on no edge in view 'Drawing View1'" in (results[2].error or "")
    assert "is on no edge" in (results[3].error or "")
    assert "can't be taken from a detail view" in (results[4].error or "")


@pytest.mark.asyncio
async def test_balloons_one_per_component() -> None:
    assembly = await _drawing(components=2)
    part = await _drawing()

    two = await assembly.add_balloons("drawing view1", "Top")
    again = await assembly.add_balloons("Drawing View1")
    one = await part.add_balloons("Drawing View1", ignore_multiple=False)

    assert two.data["balloons"] == [{"item": "1"}, {"item": "2"}]
    assert two.data["layout"] == "top" and two.data["view"] == "Drawing View1"
    assert "added no balloons to view 'Drawing View1'" in (again.error or "")
    assert one.data["count"] == 1 and one.data["balloons_in_view"] == 1


@pytest.mark.asyncio
async def test_balloon_refusals() -> None:
    adapter = await _drawing()
    part = MockSolidWorksAdapter({})
    await part.connect()
    await part.create_part()

    results = [
        await adapter.add_balloons(""),
        await adapter.add_balloons("Drawing View1", "round"),
        await adapter.add_balloons("Nope"),
        await part.add_balloons("Drawing View1"),
        await part.create_auxiliary_view("Drawing View1", [60, 20, 10]),
    ]

    assert "view must be a drawing view's name" in (results[0].error or "")
    assert "layout must be one of" in (results[1].error or "")
    assert "No view named 'Nope'" in (results[2].error or "")
    assert results[3].error == "add_balloons needs an active drawing document"
    assert "needs an active drawing document" in (results[4].error or "")
