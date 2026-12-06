r"""Transient thermal studies (add-transient-thermal), on real SolidWorks.

A 20 x 10 x 100 mm Plain Carbon Steel bar (rho 7800 kg/m^3, c 440 J/kg.K,
k 43 W/m.K; V = 2e-5 m^3, A = 6.4e-3 m^2). The tools go through MCP as an
agent would call them:

- From 100 degC, convection 25 W/m^2.K to 20 degC on all six faces, 1000 s
  in 50 s steps. Lumped (Bi = h (V/A) / k = 0.0018), tau = rho c V / (h A)
  = 429 s. SOLIDWORKS steps backward Euler, so step n is
  20 + 80 / (1 + 50/tau)^n: 28.8 degC at 1000 s (the exact curve gives
  27.8; the step is what lags).
- Insulated, from 20 degC, 10 W into one end for 100 s: no fixed temperature
  or convection is needed. The mean rise is P t / (rho c V) = 14.6 K, so the
  heated end ends above 34.6 degC and nothing falls below 20.
- That second study, still steady state with heat in only, is refused
  before it solves; set_thermal_transient then lets it run.

Run with::

    powershell -ExecutionPolicy Bypass -File tests\scripts\live_demo.ps1 `
        -Test tests/live/test_live_sw_thermal_transient.py::test_a_bar_cools_and_heats

Collected only with ``SOLIDWORKS_MCP_RUN_REAL_INTEGRATION=1`` on Windows (see
``tests/live/conftest.py``).
"""

from __future__ import annotations

import pytest

from tests.live.evidence import evidence
from tests.live.test_live_sw_static_simulation import _ok, _part_template, _tools

_RHO, _C, _VOLUME, _AREA, _H = 7800.0, 440.0, 2e-5, 6.4e-3, 25.0
_FACES = [
    [10, 5, 0],
    [10, 5, 100],
    [0, 5, 50],
    [20, 5, 50],
    [10, 0, 50],
    [10, 10, 50],
]


@pytest.mark.asyncio
async def test_a_bar_cools_and_heats(scratch):
    from solidworks_mcp.adapters.base import ExtrusionParameters

    adapter = scratch.adapter
    tools = await _tools(adapter)
    assert (await adapter.create_part(template=_part_template())).is_success
    assert (await adapter.create_sketch("Front")).is_success
    assert (await adapter.add_rectangle(0, 0, 20, 10)).is_success
    assert (await adapter.exit_sketch()).is_success
    assert (await adapter.create_extrusion(ExtrusionParameters(depth=100))).is_success
    load = tools["add_thermal_load"]
    material = {"material_name": "Plain Carbon Steel"}

    await _ok(tools["create_study"], {"name": "Cool", "study_type": "thermal"}, "cool")
    await _ok(tools["set_study_material"], material, "material")
    await _ok(
        load,
        {"faces": _FACES, "load_type": "convection", "value": _H, "ambient_c": 20},
        "convection on every face",
    )
    made = await _ok(
        tools["set_thermal_transient"],
        {"total_time_s": 1000, "time_step_s": 50, "initial_temperature_c": 100},
        "transient from 100 degC",
    )
    await _ok(tools["run_study"], {}, "run cool")
    cool = await _ok(tools["get_study_results"], {}, "results cool")

    await _ok(tools["create_study"], {"name": "Warm", "study_type": "thermal"}, "warm")
    await _ok(tools["set_study_material"], material, "material")
    await _ok(
        load,
        {"faces": [[10, 5, 100]], "load_type": "heat_power", "value": 10},
        "10 W into one end",
    )
    refused = await tools["run_study"]({})
    evidence("steady with heat only (refused)", refused)
    await _ok(
        tools["set_thermal_transient"],
        {"total_time_s": 100, "time_step_s": 10, "initial_temperature_c": 20},
        "transient from 20 degC",
    )
    await _ok(tools["run_study"], {}, "run warm")
    warm = await _ok(tools["get_study_results"], {}, "results warm")

    tau = _RHO * _C * _VOLUME / (_H * _AREA)
    hand = [20 + 80 / (1 + 50 / tau) ** n for n in range(1, 21)]
    evidence("hand backward Euler (degC)", [round(t, 2) for t in hand])
    assert made["steps"] == 20 and made["initial_temperature_c"] == 100.0
    assert cool["solution"] == "transient" and cool["time_s"] == 1000.0
    assert len(cool["history"]) == 20
    for row, want in zip(cool["history"], hand, strict=True):
        assert (row["min_c"] + row["max_c"]) / 2 == pytest.approx(want, rel=0.01)
    assert cool["temperature_c"]["max"] == pytest.approx(hand[-1], rel=0.01)

    rise = 10 * 100 / (_RHO * _C * _VOLUME)
    assert refused["status"] == "error" and refused["error_type"] == "invalid_input"
    assert len(warm["history"]) == 10
    assert warm["temperature_c"]["max"] > 20 + rise
    assert warm["temperature_c"]["min"] >= 20 - 0.01
