"""Mock-adapter parity for thermal studies."""

from __future__ import annotations

import pytest

from tests.solidworks_mcp.adapters.test_mock_adapter_simulation import _block


@pytest.mark.asyncio
async def test_a_heated_bar() -> None:
    adapter = await _block()
    assert (await adapter.create_study("Static")).is_success
    static = await adapter.add_thermal_load(["mock:1"], "temperature", 0)
    assert (await adapter.create_study("Heat", "thermal")).is_success
    await adapter.set_study_material("AISI 1020")

    power = await adapter.add_thermal_load(["mock:1"], "heat_power", 10)
    short = await adapter.run_study()
    cold = await adapter.add_thermal_load(["mock:0"], "temperature", 0)
    air = await adapter.add_thermal_load(["mock:0"], "convection", 25, 20)
    ran = await adapter.run_study()
    read = await adapter.get_study_results()
    bad = await adapter.add_thermal_load([], "temperature", 0)
    bad_kind = await adapter.add_thermal_load(["mock:1"], "glow", 0)
    gone = await adapter.add_thermal_load(["mock:1"], "temperature", 0, study="Nope")
    off = await adapter.add_thermal_load(["mock:99"], "temperature", 0)

    assert "is not a thermal study" in (static.error or "")
    assert power.data["unit"] == "W" and power.data["thermal_loads"] == ["heat_power"]
    assert "temperature or convection" in (short.error or "")
    assert cold.data["thermal_loads"] == ["heat_power", "temperature"]
    assert air.data["ambient_c"] == 20.0
    assert ran.is_success
    assert read.data["study_type"] == "thermal"
    assert read.data["temperature_c"]["max"] == 116.279
    assert read.data["heat_flux_w_m2"]["max"] == 50000.0
    assert bad.error and bad_kind.error and gone.error and off.error


@pytest.mark.asyncio
async def test_convection_only_and_no_document() -> None:
    from solidworks_mcp.adapters.mock_adapter import MockSolidWorksAdapter

    empty = MockSolidWorksAdapter({})
    await empty.connect()
    nothing = await empty.add_thermal_load(["mock:1"], "temperature", 0)
    adapter = await _block()
    await adapter.create_study("Heat", "thermal")
    await adapter.set_study_material("AISI 1020")
    await adapter.add_thermal_load(["mock:0"], "convection", 25, 20)
    await adapter.run_study()

    read = await adapter.get_study_results()

    assert nothing.error
    assert read.data["temperature_c"]["min"] == 20.0
