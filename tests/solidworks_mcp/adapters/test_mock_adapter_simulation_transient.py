"""Mock-adapter parity for transient thermal studies."""

from __future__ import annotations

import pytest

from tests.solidworks_mcp.adapters.test_mock_adapter_simulation import _block


@pytest.mark.asyncio
async def test_a_bar_cools() -> None:
    adapter = await _block()
    assert (await adapter.create_study("Static")).is_success
    static = await adapter.set_thermal_transient(1000, 50, 100)
    assert (await adapter.create_study("Cool", "thermal")).is_success
    await adapter.set_study_material("AISI 1020")
    await adapter.add_thermal_load(["mock:0"], "convection", 25, 20)

    steady = await adapter.run_study()
    made = await adapter.set_thermal_transient(1000, 50, 100)
    again = await adapter.set_thermal_transient(1000, 50, 100)
    loads = await adapter.add_thermal_load(["mock:1"], "heat_flux", 1)
    ran = await adapter.run_study()
    read = await adapter.get_study_results()
    bad = await adapter.set_thermal_transient(1, 2, 100)
    gone = await adapter.set_thermal_transient(10, 1, 20, study="Nope")

    assert "is not a thermal study" in (static.error or "")
    assert steady.is_success
    assert made.data["steps"] == 20 and again.data == made.data
    assert loads.data["thermal_loads"] == [
        "convection",
        "initial_temperature",
        "heat_flux",
    ]
    assert ran.is_success
    assert read.data["solution"] == "transient" and read.data["time_s"] == 1000.0
    assert len(read.data["history"]) == 20
    assert read.data["temperature_c"]["max"] == round(20 + 80 / (1 + 50 / 429) ** 20, 4)
    assert "at least time_step_s" in (bad.error or "") and gone.error


@pytest.mark.asyncio
async def test_insulated_heating_and_refusals() -> None:
    from solidworks_mcp.adapters.mock_adapter import MockSolidWorksAdapter

    empty = MockSolidWorksAdapter({})
    await empty.connect()
    nothing = await empty.set_thermal_transient(10, 1, 20)
    assembly = MockSolidWorksAdapter({})
    await assembly.connect()
    await assembly.create_assembly()
    on_assembly = await assembly.set_thermal_transient(10, 1, 20)

    adapter = await _block()
    await adapter.create_study("Warm", "thermal")
    await adapter.set_study_material("AISI 1020")
    await adapter.add_thermal_load(["mock:1"], "heat_power", 10)
    await adapter.set_thermal_transient(10, 5, 20)
    ran = await adapter.run_study()
    read = await adapter.get_study_results()

    assert nothing.error
    assert on_assembly.error == "set_thermal_transient works on a part."
    assert ran.is_success
    assert [row["time_s"] for row in read.data["history"]] == [5.0, 10.0]
