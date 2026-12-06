r"""Steady-state thermal studies (add-thermal-study), on real SolidWorks.

A 20 x 10 x 100 mm Plain Carbon Steel bar (Front Plane rectangle extruded
100 mm along z; k = 43 W/m.K, A = 2e-4 m^2, L = 0.1 m). The tools go
through MCP as an agent would call them; the sides are insulated:

- 0 degC on the z = 0 end, 10 W into the z = 100 end: T_max = P L / (k A)
  = 116.28 degC, heat flux P / A = 50 000 W/m^2;
- the same with a heat flux of 50 000 W/m^2 instead of the power: the same;
- 100 degC on the z = 0 end, convection 25 W/m^2.K to 20 degC on the
  z = 100 end: T_end = 20 + 80 / (h (L/k + 1/h)) = 95.60 degC, flux
  1890.1 W/m^2;
- a study with heat in but no temperature or convection is refused before it
  solves.

Run with::

    powershell -ExecutionPolicy Bypass -File tests\scripts\live_demo.ps1 `
        -Test tests/live/test_live_sw_thermal_study.py::test_a_heated_bar

Collected only with ``SOLIDWORKS_MCP_RUN_REAL_INTEGRATION=1`` on Windows (see
``tests/live/conftest.py``).
"""

from __future__ import annotations

import pytest

from tests.live.test_live_sw_static_simulation import _ok, _part_template, _tools

_K, _AREA, _LENGTH = 43.0, 2e-4, 0.1
_COLD, _HOT = [10.0, 5.0, 0.0], [10.0, 5.0, 100.0]


async def _study(tools, name):  # noqa: ANN001, ANN202
    await _ok(
        tools["create_study"], {"name": name, "study_type": "thermal"}, f"create {name}"
    )
    await _ok(
        tools["set_study_material"], {"material_name": "Plain Carbon Steel"}, "material"
    )


async def _solve(tools, label):  # noqa: ANN001, ANN202
    await _ok(tools["run_study"], {}, f"run {label}")
    return await _ok(tools["get_study_results"], {}, f"results {label}")


@pytest.mark.asyncio
async def test_a_heated_bar(scratch):
    from solidworks_mcp.adapters.base import ExtrusionParameters

    adapter = scratch.adapter
    tools = await _tools(adapter)
    assert (await adapter.create_part(template=_part_template())).is_success
    assert (await adapter.create_sketch("Front")).is_success
    assert (await adapter.add_rectangle(0, 0, 20, 10)).is_success
    assert (await adapter.exit_sketch()).is_success
    assert (await adapter.create_extrusion(ExtrusionParameters(depth=100))).is_success
    load = tools["add_thermal_load"]
    hand_power = 10 * _LENGTH / (_K * _AREA)

    await _study(tools, "Power")
    await _ok(
        load, {"faces": [_COLD], "load_type": "temperature", "value": 0}, "0 degC end"
    )
    await _ok(
        load, {"faces": [_HOT], "load_type": "heat_power", "value": 10}, "10 W end"
    )
    power = await _solve(tools, "power")

    await _study(tools, "Flux")
    await _ok(
        load, {"faces": [_COLD], "load_type": "temperature", "value": 0}, "0 degC end"
    )
    await _ok(
        load,
        {"faces": [_HOT], "load_type": "heat_flux", "value": 50000},
        "50 kW/m2 end",
    )
    flux = await _solve(tools, "flux")

    await _study(tools, "Air")
    await _ok(
        load,
        {"faces": [_COLD], "load_type": "temperature", "value": 100},
        "100 degC end",
    )
    await _ok(
        load,
        {"faces": [_HOT], "load_type": "convection", "value": 25, "ambient_c": 20},
        "convection end",
    )
    air = await _solve(tools, "convection")

    await _study(tools, "Unbounded")
    await _ok(
        load, {"faces": [_HOT], "load_type": "heat_power", "value": 10}, "heat only"
    )
    refused = await tools["run_study"]({})

    assert power["temperature_c"]["max"] == pytest.approx(hand_power, rel=0.005)
    assert power["temperature_c"]["min"] == pytest.approx(0.0, abs=0.01)
    assert power["heat_flux_w_m2"]["max"] == pytest.approx(50000.0, rel=0.005)
    assert flux["temperature_c"]["max"] == pytest.approx(hand_power, rel=0.005)
    resistance = _LENGTH / _K + 1 / 25.0
    hand_air = 20 + 80 / (25.0 * resistance)
    assert air["temperature_c"]["min"] == pytest.approx(hand_air, rel=0.005)
    assert air["heat_flux_w_m2"]["max"] == pytest.approx(80 / resistance, rel=0.005)
    assert refused["status"] == "error" and refused["error_type"] == "invalid_input"
