"""The flow simulation tools on the mock adapter."""

from __future__ import annotations

from typing import Any

import pytest

from solidworks_mcp.adapters.base import ExtrusionParameters
from solidworks_mcp.tools.simulation import (
    AddFlowBoundaryInput,
    AddFlowGoalInput,
    AddFlowHeatSourceInput,
    AddFlowLidsInput,
    CreateFlowProjectInput,
    ExportFlowPlotInput,
    GetFlowFieldInput,
    SetFlowAmbientInput,
    SetFlowHeatTransferInput,
    SetFlowMeshInput,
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
    assert GetFlowFieldInput(quantities=["Velocity Y"]).quantities == ["velocity_y"]
    assert (
        SetFlowHeatTransferInput(
            conduction=True, solid_material=r"Metals\Copper"
        ).solid_material
        == r"Pre-Defined\Metals\Copper"
    )
    assert SetFlowHeatTransferInput(conduction=False).solid_material is None
    assert AddFlowHeatSourceInput(faces=["f"], kind="Heat Flux", value=5).kind == (
        "heat_flux"
    )
    assert SetFlowAmbientInput(velocity_mps=[1, 0, 0]).velocity_mps == [1.0, 0.0, 0.0]
    assert SetFlowMeshInput(level=5).level == 5
    plot = ExportFlowPlotInput(
        quantity="Velocity",
        plane="YX",
        offset_mm=0,
        bounds_mm=[0, 1, 0, 1],
        output_path="C:\\o\v.png",
    )
    assert (plot.quantity, plot.plane) == ("velocity", "xy")
    assert AddFlowLidsInput(face_points_mm=[[10, 0, 0]]).thickness_mm == 3.0
    for model, kwargs in (
        (AddFlowLidsInput, {"face_points_mm": [[10, 0, 0]], "thickness_mm": 0}),
        (
            ExportFlowPlotInput,
            {
                "quantity": "velocity",
                "plane": "ab",
                "offset_mm": 0,
                "bounds_mm": [0, 1, 0, 1],
                "output_path": "C:\\o\v.png",
            },
        ),
        (SetFlowAmbientInput, {}),
        (SetFlowMeshInput, {"level": 0}),
        (SetFlowHeatTransferInput, {"conduction": True, "solid_material": ""}),
        (AddFlowHeatSourceInput, {"faces": ["f"], "kind": "glow", "value": 1}),
        (GetFlowFieldInput, {"quantities": ["swirl"]}),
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
async def test_the_tools(mcp_server, mock_adapter, mock_config, tmp_path) -> None:  # noqa: ANN001
    await register_simulation_tools(mcp_server, mock_adapter, mock_config)
    tools: dict[str, Any] = {t.name: t.fn for t in await mcp_server.list_tools()}
    await mock_adapter.create_part()
    await mock_adapter.create_sketch("Front")
    await mock_adapter.add_rectangle(0, 0, 20, 10)
    await mock_adapter.exit_sketch()
    await mock_adapter.create_extrusion(ExtrusionParameters(depth=100))

    lids = await tools["add_flow_lids"]({"face_points_mm": [[10, 5, 0]]})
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
    field = await tools["get_flow_field"](
        {"quantities": ["velocity"], "points_mm": [[0, 150, 0], [10, 100, 0]]}
    )
    ranges = await tools["get_flow_field"]({})
    out = str(tmp_path / "v.png")
    plot = await tools["export_flow_plot"](
        {
            "quantity": "velocity",
            "plane": "xy",
            "offset_mm": 0,
            "bounds_mm": [-6, 6, 0, 200],
            "output_path": out,
            "pixels": 40,
        }
    )
    ambient = await tools["set_flow_ambient"]({"temperature_k": 300})
    mesh = await tools["set_flow_mesh"]({"level": 4})
    heat = await tools["set_flow_heat_transfer"](
        {"conduction": True, "solid_material": r"Metals\Aluminum"}
    )
    source = await tools["add_flow_heat_source"](
        {"faces": ["mock:2"], "kind": "power", "value": 1}
    )

    assert lids["message"] == "Added 1 lid(s), 3.0 mm thick"
    assert made["message"] == "Created flow project 'Pipe'"
    assert inlet["message"] == "Added Inlet Velocity 1: 0.01 m/s on 1 face(s)"
    assert goal["message"] == "Added goal SG Volume Flow 3 on 1 face(s)"
    assert ran["message"] == "Solved: SG Volume Flow 3 = 7.85e-07 m^3/s"
    assert read["message"] == "SG Volume Flow 3 = 7.85e-07 m^3/s"
    assert plot["message"] == f"Wrote {out}: velocity 1 to 1 m/s"
    assert ambient["message"] == "Ambient [0.0, 0.0, 0.0] m/s, 101325.0 Pa, 300.0 K"
    assert mesh["message"] == "Global mesh level 4"
    assert heat["message"] == (
        r"Heat conduction in solids on; solid Pre-Defined\Metals\Aluminum"
    )
    assert source["message"] == "Added SS Heat Generation Rate 1: 1.0 W on 1 face(s)"
    assert field["message"] == "velocity 0 to 0.02 m/s; 1 of 2 point(s) in the fluid"
    assert ranges["message"] == ("pressure 0 to 101325 Pa; velocity 0 to 0.02 m/s")


@pytest.mark.asyncio
async def test_a_project_with_no_goals_reads_none(
    mcp_server,
    mock_adapter,
    mock_config,  # noqa: ANN001
) -> None:
    await register_simulation_tools(mcp_server, mock_adapter, mock_config)
    tools: dict[str, Any] = {t.name: t.fn for t in await mcp_server.list_tools()}
    await mock_adapter.create_part()
    mock_adapter._flow_projects = {
        "P": {
            "name": "P",
            "features": [],
            "goals": [],
            "solved_for": mock_adapter._mock_geometry(),
        }
    }

    read = await tools["get_flow_results"]({})

    assert read["message"] == "No goals"
