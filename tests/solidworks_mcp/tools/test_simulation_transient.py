"""The transient thermal tool on the mock adapter."""

from __future__ import annotations

from typing import Any

import pytest

from solidworks_mcp.adapters.base import ExtrusionParameters
from solidworks_mcp.tools.simulation import (
    SetThermalTransientInput,
    register_simulation_tools,
)


def test_input_validates() -> None:
    made = SetThermalTransientInput(
        total_time_s=60, time_step_s=6, initial_temperature_c=80
    )
    assert made.study is None
    for kwargs in (
        {"total_time_s": 60, "time_step_s": 0, "initial_temperature_c": 80},
        {"total_time_s": 6000, "time_step_s": 1, "initial_temperature_c": 80},
        {"total_time_s": 60, "time_step_s": 6, "initial_temperature_c": -400},
    ):
        with pytest.raises(ValueError):
            SetThermalTransientInput(**kwargs)


@pytest.mark.asyncio
async def test_the_tool(mcp_server, mock_adapter, mock_config) -> None:  # noqa: ANN001
    await register_simulation_tools(mcp_server, mock_adapter, mock_config)
    tools: dict[str, Any] = {t.name: t.fn for t in await mcp_server.list_tools()}
    await mock_adapter.create_part()
    await mock_adapter.create_sketch("Front")
    await mock_adapter.add_rectangle(0, 0, 20, 10)
    await mock_adapter.exit_sketch()
    await mock_adapter.create_extrusion(ExtrusionParameters(depth=100))

    await tools["create_study"]({"name": "Cool", "study_type": "thermal"})
    await tools["set_study_material"]({"material_name": "AISI 1020"})
    await tools["add_thermal_load"](
        {"faces": ["mock:1"], "load_type": "convection", "value": 25, "ambient_c": 20}
    )
    made = await tools["set_thermal_transient"](
        {"total_time_s": 1000, "time_step_s": 50, "initial_temperature_c": 100}
    )
    await tools["run_study"]({})
    read = await tools["get_study_results"]({})

    assert made["message"] == (
        "Study Cool is transient: 1000.0 s in 20 steps of 50.0 s from 100.0 degC"
    )
    assert read["message"] == (
        "At 1000.0 s: temperature 28.8212 to 28.8212 degC (20 steps in history)"
    )
