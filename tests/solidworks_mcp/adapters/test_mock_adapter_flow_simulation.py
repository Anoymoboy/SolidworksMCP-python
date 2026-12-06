"""Mock-adapter parity for flow projects."""

from __future__ import annotations

import pytest

from solidworks_mcp.adapters.mock_adapter import MockSolidWorksAdapter
from tests.solidworks_mcp.adapters.test_mock_adapter_simulation import _block


@pytest.mark.asyncio
async def test_a_pipe_project() -> None:
    adapter = await _block()
    none_yet = await adapter.add_flow_goal(["mock:0"], "static_pressure")
    made = await adapter.create_flow_project("Pipe")
    again = await adapter.create_flow_project("Pipe")
    blank = await adapter.create_flow_project(" ")
    inlet = await adapter.add_flow_boundary(["mock:0"], "inlet_velocity", 0.01)
    short = await adapter.run_flow_project()
    unread = await adapter.get_flow_results()
    out = await adapter.add_flow_boundary(["mock:1"], "Environment Pressure", 101325)
    goal = await adapter.add_flow_goal(["mock:0"], "static_pressure", "average", "Pipe")
    flow = await adapter.add_flow_goal(["mock:1"], "volume_flow")
    unsolved = await adapter.get_flow_field()
    ran = await adapter.run_flow_project("Pipe")
    field = await adapter.get_flow_field(["velocity"], [[0, 150, 0], [10, 100, 0]])
    bad_field = await adapter.get_flow_field(["swirl"])
    no_field = await adapter.get_flow_field(project="Nope")
    read = await adapter.get_flow_results()
    bad_kind = await adapter.add_flow_boundary(["mock:0"], "suction", 1)
    bad_goal = await adapter.add_flow_goal(["mock:0"], "volume_flow", "average")
    off = await adapter.add_flow_boundary(["mock:99"], "inlet_velocity", 1)
    gone = await adapter.run_flow_project("Nope")

    assert "has no flow project" in (none_yet.error or "")
    assert made.data == {
        "project": "Pipe",
        "template": r"C:\ProgramData\COSMOS Applications\Flow Simulation 2025"
        r"\template\internal_water.fwp",
        "projects": ["Pipe"],
    }
    assert "already has a flow project" in (again.error or "")
    assert "name must be" in (blank.error or "")
    assert inlet.data["name"] == "Inlet Velocity 1"
    assert inlet.data["unit"] == "m/s" and inlet.data["faces"] == ["Body1//Face<1>"]
    assert "needs a pressure opening" in (short.error or "")
    assert "has no results" in (unread.error or "")
    assert out.data["condition"] == "environment_pressure"
    assert goal.data["name"] == "SG Average Static Pressure 3"
    assert flow.data["calculate"] is None and flow.data["unit"] == "m^3/s"
    assert ran.data["conditions"] == ["inlet_velocity", "environment_pressure"]
    assert [g["value"] for g in ran.data["goals"]] == [101325.0, 7.85e-7]
    assert read.data["goals"] == ran.data["goals"]
    assert "has no results" in (unsolved.error or "")
    assert field.data["quantities"]["velocity"]["max"] == 0.02
    assert [p["in_fluid"] for p in field.data["points"]] == [True, False]
    assert field.data["points"][1]["velocity"] is None
    assert "not 'swirl'" in (bad_field.error or "")
    assert "No flow project named 'Nope'" in (no_field.error or "")
    assert "condition must be one of" in (bad_kind.error or "")
    assert "leave calculate out" in (bad_goal.error or "")
    assert off.error
    assert "No flow project named 'Nope'" in (gone.error or "")


@pytest.mark.asyncio
async def test_documents_it_works_on() -> None:
    empty = MockSolidWorksAdapter({})
    await empty.connect()
    no_model = await empty.run_flow_project()
    no_project = await empty.create_flow_project("P")
    no_goal = await empty.add_flow_goal(["mock:0"], "velocity")
    await empty.create_part()
    unmade = await empty.get_flow_results()
    await empty.create_assembly()
    assembly = await empty.get_flow_results()
    no_part_field = await empty.get_flow_field()

    assert no_model.error == "No active model" == no_project.error == no_goal.error
    assert "has no flow project" in (unmade.error or "")
    assert "works on a part" in (assembly.error or "")
    assert "works on a part" in (no_part_field.error or "")
