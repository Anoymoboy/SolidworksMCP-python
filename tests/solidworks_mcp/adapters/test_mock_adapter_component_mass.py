"""Mock-adapter parity for per-component mass properties."""

from __future__ import annotations

import pytest

from solidworks_mcp.adapters.mock_adapter import MockSolidWorksAdapter


@pytest.mark.asyncio
async def test_components() -> None:
    adapter = MockSolidWorksAdapter({})
    await adapter.connect()
    await adapter.create_part()
    on_part = await adapter.get_component_mass_properties()
    await adapter.create_assembly()
    await adapter.insert_component("block.sldprt")
    await adapter.insert_component("block.sldprt", 80)

    every = await adapter.get_component_mass_properties()
    one = await adapter.get_component_mass_properties(["Component-2"])
    bad = await adapter.get_component_mass_properties([])
    unknown = await adapter.get_component_mass_properties(["nope"])

    assert on_part.error
    assert every.data["count"] == 2 and every.data["assembly_mass_g"] == 48.0
    assert every.data["components"][0]["share_pct"] == 50.0
    assert [c["name"] for c in one.data["components"]] == ["component-2"]
    assert "components must be a list" in (bad.error or "")
    assert "No component named 'nope'" in (unknown.error or "")
