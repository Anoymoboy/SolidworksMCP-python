"""Mock-adapter parity for section, detail and projected views."""

from __future__ import annotations

import pytest

from solidworks_mcp.adapters.mock_adapter import MockSolidWorksAdapter


async def _drawing() -> MockSolidWorksAdapter:
    adapter = MockSolidWorksAdapter({})
    await adapter.connect()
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
async def test_views_from_a_front_view() -> None:
    adapter = await _drawing()

    section = await adapter.create_section_view("drawing view1", [30, 20, 5])
    flat = await adapter.create_section_view(
        "Drawing View1", [30, 20, 5], "horizontal", position_mm=[150, 40]
    )
    detail = await adapter.create_detail_view("Drawing View1", [30, 20, 10], 8)
    scaled = await adapter.create_detail_view(
        "Drawing View1", [30, 20, 10], 4, "4:1", "M"
    )
    right = await adapter.create_projected_view("Drawing View1", "right")
    above = await adapter.create_projected_view("Drawing View1", "above", [150, 260])
    listed = await adapter.analyze_drawing_views()

    assert section.data["name"] == "Section View A-A"
    assert (
        section.data["type"] == "section" and section.data["parent"] == "Drawing View1"
    )
    assert section.data["position_mm"] == [225.0, 150.0]
    assert flat.data["name"] == "Section View B-B" and flat.data["position_mm"] == [
        150.0,
        40.0,
    ]
    assert (
        detail.data["name"] == "Detail View C (2 : 1)" and detail.data["scale"] == "2:1"
    )
    assert scaled.data["name"] == "Detail View M (4 : 1)"
    assert right.data["type"] == "projected" and right.data["name"] == "Drawing View6"
    assert above.data["position_mm"] == [150.0, 260.0]
    assert listed.data["count"] == 7
    assert [v["type"] for v in listed.data["views"]] == [
        "model",
        "section",
        "section",
        "detail",
        "detail",
        "projected",
        "projected",
    ]


@pytest.mark.asyncio
async def test_refusals() -> None:
    adapter = await _drawing()

    results = {
        "view": await adapter.create_section_view("", [0, 0, 0]),
        "unknown": await adapter.create_section_view("Nope", [30, 20, 5]),
        "outside": await adapter.create_section_view("Drawing View1", [90, 20, 5]),
        "radius": await adapter.create_detail_view("Drawing View1", [30, 20, 5], 0),
        "bool_radius": await adapter.create_detail_view(
            "Drawing View1", [30, 20, 5], True
        ),
        "detail_view": await adapter.create_detail_view("Nope", [30, 20, 5], 3),
        "side": await adapter.create_projected_view("Drawing View1", "up"),
        "projected_view": await adapter.create_projected_view("Nope", "left"),
    }

    assert "must be a drawing view's name" in (results["view"].error or "")
    assert (results["unknown"].error or "").startswith("No view named 'Nope'")
    assert "outside view 'Drawing View1'" in (results["outside"].error or "")
    assert "radius_mm must be a positive" in (results["radius"].error or "")
    assert "radius_mm must be a positive" in (results["bool_radius"].error or "")
    assert "No view named 'Nope'" in (results["detail_view"].error or "")
    assert "side must be one of" in (results["side"].error or "")
    assert "No view named 'Nope'" in (results["projected_view"].error or "")


@pytest.mark.asyncio
async def test_views_need_a_drawing() -> None:
    adapter = MockSolidWorksAdapter({})
    await adapter.connect()
    await adapter.create_part()

    results = [
        await adapter.create_section_view("V", [0, 0, 0]),
        await adapter.create_detail_view("V", [0, 0, 0], 1),
        await adapter.create_projected_view("V", "left"),
        await adapter.analyze_drawing_views(),
    ]

    assert all("needs an active drawing document" in (r.error or "") for r in results)


@pytest.mark.asyncio
async def test_a_view_placed_without_details_gets_a_canned_one() -> None:
    adapter = await _drawing()
    adapter._drawing_views.append("Drawing View2")  # placed before details were kept

    listed = await adapter.analyze_drawing_views()

    assert listed.data["views"][1]["outline_mm"] == [65.7, 125.7, 134.3, 174.3]


@pytest.mark.asyncio
async def test_technical_drawing_views_have_details() -> None:
    adapter = MockSolidWorksAdapter({})
    await adapter.connect()
    await adapter.create_drawing()
    await adapter.create_technical_drawing({"model_path": "plate.SLDPRT"})

    listed = await adapter.analyze_drawing_views()

    assert [v["position_mm"] for v in listed.data["views"]] == [
        [100.0, 150.0],
        [220.0, 150.0],
        [340.0, 150.0],
    ]
