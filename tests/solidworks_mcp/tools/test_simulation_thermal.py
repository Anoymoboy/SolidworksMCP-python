"""The thermal tools on the mock adapter."""

from __future__ import annotations

from typing import Any

import pytest

from solidworks_mcp.adapters.base import ExtrusionParameters
from solidworks_mcp.tools.simulation import (
    AddThermalLoadInput,
    register_simulation_tools,
)


def test_inputs_validate() -> None:
    made = AddThermalLoadInput(faces=["mock:0"], load_type="Heat Flux", value=5)
    assert made.load_type == "heat_flux"
    for kwargs in (
        {"faces": ["mock:0"], "load_type": "glow", "value": 1},
        {"faces": ["mock:0"], "load_type": "convection", "value": 25},
    ):
        with pytest.raises(ValueError):
            AddThermalLoadInput(**kwargs)


@pytest.mark.asyncio
async def test_the_tools(mcp_server, mock_adapter, mock_config) -> None:  # noqa: ANN001
    await register_simulation_tools(mcp_server, mock_adapter, mock_config)
    tools: dict[str, Any] = {t.name: t.fn for t in await mcp_server.list_tools()}
    await mock_adapter.create_part()
    await mock_adapter.create_sketch("Front")
    await mock_adapter.add_rectangle(0, 0, 20, 10)
    await mock_adapter.exit_sketch()
    await mock_adapter.create_extrusion(ExtrusionParameters(depth=100))

    made = await tools["create_study"]({"name": "Heat", "study_type": "thermal"})
    await tools["set_study_material"]({"material_name": "AISI 1020"})
    cold = await tools["add_thermal_load"](
        {"faces": ["mock:0"], "load_type": "temperature", "value": 0}
    )
    air = await tools["add_thermal_load"](
        {"faces": ["mock:1"], "load_type": "convection", "value": 25, "ambient_c": 20}
    )
    power = await tools["add_thermal_load"](
        {"faces": ["mock:1"], "load_type": "heat_power", "value": 10}
    )
    await tools["run_study"]({})
    read = await tools["get_study_results"]({})

    assert made["message"] == "Created thermal study 'Heat'"
    assert cold["message"] == "Added temperature 0.0 degC on 1 face(s)"
    assert air["message"] == "Added convection 25.0 W/m^2.K to 20.0 degC on 1 face(s)"
    assert power["message"] == "Added heat power 10.0 W on 1 face(s)"
    assert (
        read["message"]
        == "Temperature 0.0 to 116.279 degC; max heat flux 50000.0 W/m^2"
    )
