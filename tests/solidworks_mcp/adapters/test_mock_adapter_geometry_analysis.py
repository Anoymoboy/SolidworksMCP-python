"""Mock-adapter parity for analyze_geometry: the cast_rays block, sampled."""

from __future__ import annotations

import pytest

from solidworks_mcp.adapters.mock_adapter import MockSolidWorksAdapter


@pytest.mark.asyncio
async def test_draft_and_thickness_on_the_block() -> None:
    adapter = MockSolidWorksAdapter({})
    await adapter.connect()
    await adapter.create_part()

    draft = await adapter.analyze_geometry("draft", [0, 0, 1])
    thick = await adapter.analyze_geometry("thickness", min_thickness_mm=25, limit=4)

    assert draft.is_success, draft.error
    assert draft.data["counts"] == {
        "positive": 1,
        "negative": 1,
        "straddle": 0,
        "requires_draft": 4,
    }
    assert [f["thickness_mm"] for f in thick.data["faces"]] == [40.0, 40.0, 30.0, 30.0]
    assert thick.data["thin_faces"] == []
    assert thick.data["truncated"] is True


@pytest.mark.asyncio
async def test_needs_a_part() -> None:
    adapter = MockSolidWorksAdapter({})
    await adapter.connect()

    result = await adapter.analyze_geometry("thickness")

    assert not result.is_success
