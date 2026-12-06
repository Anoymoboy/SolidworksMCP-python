"""Mock-adapter parity for colours."""

from __future__ import annotations

import pytest

from solidworks_mcp.adapters.mock_adapter import MockSolidWorksAdapter


@pytest.mark.asyncio
async def test_colours() -> None:
    adapter = MockSolidWorksAdapter({})
    await adapter.connect()
    await adapter.create_assembly()
    on_assembly = await adapter.set_appearance("#FF0000")
    await adapter.create_part()

    red = await adapter.set_appearance("#FF0000")
    face = await adapter.set_appearance("none", "face", [1, 2, 3])
    bad = await adapter.set_appearance("#FF0000", "edge")

    assert on_assembly.error
    assert red.data["color"] == "#FF0000"
    assert face.data["color"] is None and face.data["point_mm"] == [1.0, 2.0, 3.0]
    assert "scope must be one of" in (bad.error or "")
