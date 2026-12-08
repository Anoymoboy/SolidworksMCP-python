"""Mock-adapter parity for casting rays."""

from __future__ import annotations

import pytest

from solidworks_mcp.adapters.mock_adapter import MockSolidWorksAdapter


@pytest.mark.asyncio
async def test_rays_at_the_canned_block() -> None:
    adapter = MockSolidWorksAdapter({})
    await adapter.connect()
    down = {"origin_mm": [20, 15, 100], "direction": [0, 0, -1]}
    no_doc = await adapter.cast_rays([down])
    await adapter.create_part()

    result = await adapter.cast_rays([down])
    bad = await adapter.cast_rays([{"origin_mm": [0, 0, 0], "direction": [0, 0, 0]}])

    assert "needs an active part document" in (no_doc.error or "")
    (ray,) = result.data["rays"]
    assert [(h["entering"], h["distance_mm"]) for h in ray["hits"]] == [
        (True, 80.0),
        (False, 100.0),
    ]
    assert result.data["hit_count"] == 2 and ray["material_mm"] == 20.0
    assert bad.error == "ray 1 direction must not be zero."
