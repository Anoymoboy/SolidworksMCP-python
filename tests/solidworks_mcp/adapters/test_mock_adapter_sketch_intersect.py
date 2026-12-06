"""Mock-adapter parity for intersection curves."""

from __future__ import annotations

import pytest

from solidworks_mcp.adapters.mock_adapter import MockSolidWorksAdapter


@pytest.mark.asyncio
async def test_curves() -> None:
    adapter = MockSolidWorksAdapter({})
    await adapter.connect()
    await adapter.create_part()
    closed = await adapter.sketch_intersection_curve([[0, 0, 10]])
    await adapter.create_sketch("Right")

    made = await adapter.sketch_intersection_curve([[0, 0, 10], [0, 5, 0]])
    bad = await adapter.sketch_intersection_curve([])

    assert "No active sketch" in (closed.error or "")
    assert made.data["faces"] == 2 and len(made.data["added"]) == 2
    assert "face_points_mm must be" in (bad.error or "")
