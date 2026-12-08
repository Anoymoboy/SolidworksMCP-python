"""Mock-adapter parity for get_material_properties."""

from __future__ import annotations

import pytest

from solidworks_mcp.adapters.mock_adapter import MockSolidWorksAdapter


@pytest.mark.asyncio
async def test_canned_and_created_materials() -> None:
    adapter = MockSolidWorksAdapter({})
    await adapter.connect()
    no_doc = await adapter.get_material_properties()
    await adapter.create_part()
    bare = await adapter.get_material_properties()

    await adapter.set_material("ABS")
    plastic = await adapter.get_material_properties()
    await adapter.set_material("AISI 1020")
    steel = await adapter.get_material_properties()
    await adapter.create_material("Test Alloy", {"density_kg_m3": 2000})
    custom = await adapter.get_material_properties()

    assert "needs an active part document" in (no_doc.error or "")
    assert (
        bare.error == "The part has no material assigned; assign one with set_material."
    )
    assert plastic.data["properties"] == {
        "density_kg_m3": 1020.0,
        "elastic_modulus_mpa": 2000.0,
        "poisson_ratio": 0.394,
    }
    assert "yield_strength_mpa" in plastic.data["missing"]
    assert steel.data["properties"]["yield_strength_mpa"] == 351.571
    assert steel.data["file"] == "mock://sldmaterials/solidworks materials.sldmat"
    assert custom.data["database"] == "MCP Materials"
    assert custom.data["properties"] == {"density_kg_m3": 2000.0}
    assert custom.data["density_read_kg_m3"] == 2000.0
