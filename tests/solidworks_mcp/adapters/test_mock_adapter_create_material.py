"""Mock-adapter parity for custom materials."""

from __future__ import annotations

import pytest

from solidworks_mcp.adapters.mock_adapter import MockSolidWorksAdapter


@pytest.mark.asyncio
async def test_create_set_list_delete() -> None:
    adapter = MockSolidWorksAdapter({})
    await adapter.connect()
    no_doc = await adapter.create_material("Test Alloy", {"density_kg_m3": 2000})
    await adapter.create_part()

    made = await adapter.create_material("Test Alloy", {"density_kg_m3": 2000})
    based = await adapter.create_material(
        "Light Steel",
        {"density_kg_m3": 7000},
        "Steel",
        based_on="AISI 1020",
        apply=False,
    )
    twice = await adapter.create_material("test alloy", {"density_kg_m3": 1})
    replaced = await adapter.create_material(
        "test alloy", {"density_kg_m3": 2500}, replace=True
    )
    listed = await adapter.list_available_materials("light")
    assigned = await adapter.set_material("Light Steel", "MCP Materials")

    assert "needs an active part document" in (no_doc.error or "")
    assert made.data["assigned"] == "Test Alloy"
    assert made.data["density_read_kg_m3"] == 2000.0
    assert made.data["path"] == "mock://Custom Materials/MCP Materials.sldmat"
    assert based.data["properties"] == {
        "density_kg_m3": 7000.0,
        "elastic_modulus_mpa": 200000.0,
        "poisson_ratio": 0.29,
    }
    assert "already holds a material 'Test Alloy'" in (twice.error or "")
    assert replaced.data["replaced"] and replaced.data["materials"] == [
        "test alloy",
        "Light Steel",
    ]
    assert listed.data == [
        {"name": "Light Steel", "classification": "Steel", "database": "MCP Materials"}
    ]
    assert assigned.is_success

    first = await adapter.delete_material("TEST ALLOY")
    last = await adapter.delete_material("Light Steel")
    gone = await adapter.delete_material("Light Steel")

    assert first.data["materials"] == ["Light Steel"]
    assert last.data["materials"] == []
    assert gone.error == (
        "There is no library 'MCP Materials' "
        "(mock://Custom Materials/MCP Materials.sldmat)."
    )


@pytest.mark.asyncio
async def test_refusals() -> None:
    adapter = MockSolidWorksAdapter({})
    await adapter.connect()
    await adapter.create_material("A", {"density_kg_m3": 1}, apply=False)

    bad = await adapter.create_material("A", {})
    mine = await adapter.create_material(
        "A", {"density_kg_m3": 1}, library="Custom Materials", apply=False
    )
    base = await adapter.create_material("B", {}, based_on="Unobtainium", apply=False)
    bad_delete = await adapter.delete_material(" ")
    mine_delete = await adapter.delete_material("A", "Custom Materials")
    unknown = await adapter.delete_material("Z")

    assert bad.error.startswith("density_kg_m3 is required")
    assert "was not written by this server" in mine.error
    assert "based_on material 'Unobtainium' is not in any" in base.error
    assert bad_delete.error == "name is required."
    assert "was not written by this server" in mine_delete.error
    assert (
        unknown.error
        == "The library 'MCP Materials' has no material 'Z'; it holds ['A']."
    )
