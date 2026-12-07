"""Mock-adapter parity for break views, cropped views and centerlines."""

from __future__ import annotations

import pytest

from solidworks_mcp.adapters.mock_adapter import MockSolidWorksAdapter
from tests.solidworks_mcp.adapters.test_mock_adapter_drawing_views import _drawing


@pytest.mark.asyncio
async def test_break_crop_and_centerlines() -> None:
    adapter = await _drawing()
    side = await adapter.create_projected_view("Drawing View1", "right")
    side_name = side.data["name"]

    same = await adapter.create_break_view("Drawing View1", [10, 0, 10], [10, 40, 10])
    broke = await adapter.create_break_view("Drawing View1", [10, 20, 10], [50, 20, 10])
    bad = await adapter.create_break_view("Drawing View1", [0, 0], [1, 0, 0])
    outside = await adapter.create_break_view("Drawing View1", [900, 0, 0], [1, 0, 0])
    cropped = await adapter.crop_view(side_name, [30, 20, 5], 5)
    again = await adapter.crop_view(side_name, [30, 20, 5], 5)
    bad_crop = await adapter.crop_view(side_name, [30, 20, 5], 0)
    unknown = await adapter.crop_view("Nope", [30, 20, 5], 5)
    lines = await adapter.add_centerlines(side_name)
    more = await adapter.add_centerlines(side_name)
    end_on = await adapter.add_centerlines("Drawing View1")
    bad_name = await adapter.add_centerlines("")
    missing = await adapter.add_centerlines("Nope")

    assert broke.data["removed_mm"] == 40.0 and broke.data["shortened_mm"] == 30.0
    assert "same x in the view" in (same.error or "")
    assert "from_mm" in (bad.error or "") and outside.error
    assert cropped.data["cropped"] and "already cropped" in (again.error or "")
    assert "radius_mm" in (bad_crop.error or "") and unknown.error
    assert lines.data["added"] == 1 and more.data["centerlines"] == 2
    assert "added no centerline" in (end_on.error or "")
    assert bad_name.error and missing.error


@pytest.mark.asyncio
async def test_a_part_is_refused() -> None:
    adapter = MockSolidWorksAdapter({})
    await adapter.connect()
    await adapter.create_part()

    refused = await adapter.add_centerlines("Drawing View1")

    assert refused.error
