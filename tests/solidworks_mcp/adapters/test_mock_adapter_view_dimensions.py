"""Mock-adapter parity for drawing dimensions and hole callouts."""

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
async def test_dimensions_of_the_plate() -> None:
    adapter = await _drawing()

    width = await adapter.add_dimension(
        "drawing view1", "horizontal", [[0, 20, 10], [60, 20, 10]]
    )
    height = await adapter.add_dimension(
        "Drawing View1", "vertical", [[30, 0, 10], [30, 40, 10]]
    )
    slant = await adapter.add_dimension(
        "Drawing View1", "aligned", [[0, 0, 10], [30, 40, 10]]
    )
    hole = await adapter.add_dimension("Drawing View1", "diameter", [[35, 20, 10]])
    radius = await adapter.add_dimension("Drawing View1", "radius", [[35, 20, 10]])
    angle = await adapter.add_dimension(
        "Drawing View1", "angle", [[0, 0, 10], [0, 40, 10]]
    )
    auto = await adapter.auto_dimension_view("Drawing View1", "chain")
    callout = await adapter.add_hole_callout("Drawing View1", [30, 25, 10])
    listed = await adapter.analyze_drawing_dimensions()

    assert (width.data["value"], width.data["name"]) == (60.0, "RD1@Drawing View1")
    assert height.data["value"] == 40.0 and slant.data["value"] == 50.0
    assert hole.data["text"] == "⌀10" and radius.data["text"] == "R5"
    assert angle.data["units"] == "deg" and angle.data["value"] == 90.0
    assert auto.data["count"] == 2 and auto.data["scheme"] == "chain"
    assert auto.data["dimensions_in_view"] == 8
    assert callout.data["text"] == "⌀10 THRU"
    assert listed.data["count"] == 9 and listed.data["per_view"] == {"Drawing View1": 9}


@pytest.mark.asyncio
async def test_refusals() -> None:
    adapter = await _drawing()

    results = {
        "kind": await adapter.add_dimension("Drawing View1", "slanted", [[0, 0, 0]]),
        "view": await adapter.add_dimension("Nope", "radius", [[35, 20, 10]]),
        "off": await adapter.add_dimension(
            "Drawing View1", "horizontal", [[0, 20, 10], [-9, 20, 10]]
        ),
        "scheme": await adapter.auto_dimension_view("Drawing View1", "spiral"),
        "auto_view": await adapter.auto_dimension_view("Nope"),
        "point": await adapter.add_hole_callout("Drawing View1", [1, 2]),
        "callout_view": await adapter.add_hole_callout("Nope", [35, 20, 10]),
        "off_plate": await adapter.add_hole_callout("Drawing View1", [-9, 20, 10]),
        "not_a_hole": await adapter.add_hole_callout("Drawing View1", [0, 20, 10]),
    }

    assert "kind must be one of" in (results["kind"].error or "")
    assert "No view named 'Nope'" in (results["view"].error or "")
    assert "is on no edge in view" in (results["off"].error or "")
    assert "scheme must be one of" in (results["scheme"].error or "")
    assert "No view named 'Nope'" in (results["auto_view"].error or "")
    assert "point_mm must be a model point" in (results["point"].error or "")
    assert "No view named 'Nope'" in (results["callout_view"].error or "")
    assert "is on no edge in view" in (results["off_plate"].error or "")
    assert "made no hole callout" in (results["not_a_hole"].error or "")


@pytest.mark.asyncio
async def test_a_detail_view_is_refused() -> None:
    adapter = await _drawing()
    detail = await adapter.create_detail_view("Drawing View1", [30, 20, 10], 8)

    result = await adapter.add_dimension(
        detail.data["name"], "diameter", [[35, 20, 10]]
    )

    assert "can't be added in a detail view" in (result.error or "")


@pytest.mark.asyncio
async def test_dimensions_need_a_drawing() -> None:
    adapter = MockSolidWorksAdapter({})
    await adapter.connect()
    await adapter.create_part()

    results = [
        await adapter.add_dimension("V", "radius", [[0, 0, 0]]),
        await adapter.auto_dimension_view("V"),
        await adapter.add_hole_callout("V", [0, 0, 0]),
        await adapter.analyze_drawing_dimensions(),
    ]

    assert all("needs an active drawing document" in (r.error or "") for r in results)


@pytest.mark.asyncio
async def test_arc_targets():
    adapter = await _drawing()
    for setting, value in [(None, 30), ("min", 25), (["center", "max"], 35)]:
        result = await adapter.add_dimension(
            "Drawing View1",
            "horizontal",
            [[0, 20, 10], [30, 25, 10]],
            arc_condition=setting,
        )
        assert result.data["value"] == value
    invalid = await adapter.add_dimension(
        "Drawing View1", "horizontal", [[0, 20, 10], [60, 20, 10]], arc_condition="max"
    )
    assert "arc endpoint" in invalid.error
