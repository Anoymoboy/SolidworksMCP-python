"""Mock-adapter parity for mass overrides."""

from __future__ import annotations

import pytest

from solidworks_mcp.adapters.mock_adapter import MockSolidWorksAdapter


@pytest.mark.asyncio
async def test_set_and_clear() -> None:
    adapter = MockSolidWorksAdapter({})
    await adapter.connect()
    no_doc = await adapter.override_mass_properties(1.0)
    await adapter.create_part()

    mass = await adapter.override_mass_properties(1.25)
    centre = await adapter.override_mass_properties(None, [10, 20, 30])
    cleared = await adapter.override_mass_properties(clear=True)
    bad = await adapter.override_mass_properties(0)

    assert "needs an active assembly or part document" in (no_doc.error or "")
    assert mass.data["before"]["mass_kg"] == 0.024
    assert mass.data["after"]["mass_kg"] == 1.25
    assert centre.data["after"]["center_of_mass_mm"] == [10.0, 20.0, 30.0]
    assert centre.data["after"]["mass_overridden"] is True
    assert cleared.data["after"]["mass_kg"] == 0.024
    assert cleared.data["after"]["center_of_mass_mm"] == [20.0, 15.0, 10.0]
    assert "mass_kg must be a positive" in (bad.error or "")
