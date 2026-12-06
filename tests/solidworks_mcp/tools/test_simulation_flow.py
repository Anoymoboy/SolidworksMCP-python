"""The flow simulation tools on the mock adapter."""

from __future__ import annotations

from typing import Any

import pytest

from solidworks_mcp.adapters.base import ExtrusionParameters
from solidworks_mcp.tools.simulation import (
    AddFlowBoundaryInput,
    AddFlowGoalInput,
    CreateFlowProjectInput,
    register_simulation_tools,
)


def test_inputs_validate() -> None:
    assert CreateFlowProjectInput(name=" Pipe ").name == "Pipe"
    boundary = AddFlowBoundaryInput(
        faces=["mock:0"], condition="Inlet Velocity", value=0.01
    )
    goal = AddFlowGoalInput(faces=["mock:0"], parameter="Static Pressure")
    assert boundary.condition == "inlet_velocity"
    assert (goal.parameter, goal.calculate) == ("static_pressure", "average")
    for model, kwargs in (
        (CreateFlowProjectInput, {"name": " "}),
        (AddFlowBoundaryInput, {"faces": ["f"], "condition": "suction", "value": 1}),
        (
            AddFlowBoundaryInput,
            {"faces": ["f"], "condition": "inlet_velocity", "value": 0},
        ),
        (
            AddFlowGoalInput,
            {"faces": ["f"], "parameter": "mass_flow", "calculate": "average"},
        ),
    ):
        with pytest.raises(ValueError):
            model(**kwargs)


@pytest.mark.asyncio
async def test_the_tools(mcp_server, mock_adapter, mock_config) -> None:  # noqa: ANN001
    await register_simulation_tools(mcp_server, mock_adapter, mock_config)
    tools: dict[str, Any] = {t.name: t.fn for t in await mcp_server.list_tools()}
    await mock_adapter.create_part()
    await mock_adapter.create_sketch("Front")
    await mock_adapter.add_rectangle(0, 0, 20, 10)
    await mock_adapter.exit_sketch()
    await mock_adapter.create_extrusion(ExtrusionParameters(depth=100))

    made = await tools["create_flow_project"]({"name": "Pipe"})
    inlet = await tools["add_flow_boundary"](
        {"faces": ["mock:0"], "condition": "inlet_velocity", "value": 0.01}
    )
    await tools["add_flow_boundary"](
        {"faces": ["mock:1"], "condition": "environment_pressure", "value": 101325}
    )
    goal = await tools["add_flow_goal"](
        {"faces": ["mock:1"], "parameter": "volume_flow"}
    )
    ran = await tools["run_flow_project"]({})
    read = await tools["get_flow_results"]({"project": "Pipe"})

    assert made["message"] == "Created flow project 'Pipe'"
    assert inlet["message"] == "Added Inlet Velocity 1: 0.01 m/s on 1 face(s)"
    assert goal["message"] == "Added goal SG Volume Flow 3 on 1 face(s)"
    assert ran["message"] == "Solved: SG Volume Flow 3 = 7.85e-07 m^3/s"
    assert read["message"] == "SG Volume Flow 3 = 7.85e-07 m^3/s"


@pytest.mark.asyncio
async def test_a_project_with_no_goals_reads_none(
    mcp_server,
    mock_adapter,
    mock_config,  # noqa: ANN001
) -> None:
    await register_simulation_tools(mcp_server, mock_adapter, mock_config)
    tools: dict[str, Any] = {t.name: t.fn for t in await mcp_server.list_tools()}
    await mock_adapter.create_part()
    mock_adapter._flow_projects = {"P": {"name": "P", "features": [], "goals": []}}

    read = await tools["get_flow_results"]({})

    assert read["message"] == "No goals"
