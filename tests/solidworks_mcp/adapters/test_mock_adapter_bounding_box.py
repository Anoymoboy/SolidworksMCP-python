"""Mock-adapter parity for the bounding box reference feature."""

from __future__ import annotations

import pytest

from solidworks_mcp.adapters.mock_adapter import MockSolidWorksAdapter


@pytest.mark.asyncio
async def test_one_box_per_part() -> None:
    adapter = MockSolidWorksAdapter({})
    await adapter.connect()
    no_doc = await adapter.add_bounding_box()
    await adapter.create_part()

    blank = await adapter.add_bounding_box(" ")
    unknown = await adapter.add_bounding_box("Plane9")
    square = await adapter.add_bounding_box("front")
    second = await adapter.add_bounding_box()

    assert "needs an active part document" in (no_doc.error or "")
    assert "bounding box plane is a plane's name" in (blank.error or "")
    assert unknown.error == "No reference plane named 'Plane9'."
    assert square.data["fit"] == "Front Plane"
    assert square.data["volume_mm3"] == 1000.0
    assert "already has a bounding box" in (second.error or "")
