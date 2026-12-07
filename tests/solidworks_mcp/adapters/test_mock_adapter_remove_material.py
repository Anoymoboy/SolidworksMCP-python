"""Mock-adapter parity for removing a material."""

from __future__ import annotations

import pytest

from solidworks_mcp.adapters.mock_adapter import MockSolidWorksAdapter


@pytest.mark.asyncio
async def test_remove() -> None:
    adapter = MockSolidWorksAdapter({})
    await adapter.connect()
    no_doc = await adapter.remove_material()
    await adapter.create_part()
    assert (await adapter.set_material("AISI 1020")).is_success

    removed = await adapter.remove_material()
    again = await adapter.remove_material("Default")

    assert "needs an active part document" in (no_doc.error or "")
    assert removed.data["removed"] == "AISI 1020"
    assert again.data == {"removed": None, "material": None, "configuration": "Default"}
