"""Mock-adapter parity for sketch text."""

from __future__ import annotations

import pytest

from solidworks_mcp.adapters.mock_adapter import MockSolidWorksAdapter


@pytest.mark.asyncio
async def test_text_in_the_open_sketch() -> None:
    adapter = MockSolidWorksAdapter({})
    await adapter.connect()
    await adapter.create_part()

    closed = await adapter.add_sketch_text("AB", 10, 20)
    await adapter.create_sketch("Front")
    plain = await adapter.add_sketch_text("AB", 10, 20)
    sized = await adapter.add_sketch_text("A B", 0, 0, 5, "Arial", bold=True)
    bad = await adapter.add_sketch_text("AB", 0, 0, -1)

    assert "No active sketch" in (closed.error or "")
    assert plain.data == {
        "text": "AB",
        "position_mm": [10.0, 20.0],
        "height_mm": 3.175,
        "font": "Century Gothic",
        "bold": False,
        "italic": False,
        "edge_count": 8,
    }
    assert sized.data["height_mm"] == 5.0 and sized.data["font"] == "Arial"
    assert sized.data["bold"] is True and sized.data["edge_count"] == 8
    assert "height must be above 0" in (bad.error or "")
