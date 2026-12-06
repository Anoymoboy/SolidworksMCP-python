"""Mock-adapter parity for the 3-point arc."""

from __future__ import annotations

import pytest

from solidworks_mcp.adapters.mock_adapter import MockSolidWorksAdapter


@pytest.mark.asyncio
async def test_arc() -> None:
    adapter = MockSolidWorksAdapter({})
    await adapter.connect()
    await adapter.create_part()
    closed = await adapter.add_arc_3_point([-20, 0], [20, 0], [0, 20])
    await adapter.create_sketch("Front")

    made = await adapter.add_arc_3_point([-20, 0], [20, 0], [0, 20])
    line = await adapter.add_arc_3_point([0, 0], [1, 0], [2, 0])

    assert "No active sketch" in (closed.error or "")
    assert made.data["radius_mm"] == 20.0 and made.data["id"].startswith("Arc")
    assert "not on one line" in (line.error or "")
