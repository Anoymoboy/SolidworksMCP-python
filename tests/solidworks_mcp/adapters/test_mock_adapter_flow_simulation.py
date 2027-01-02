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
    assert "has no flow project" in (assembly.error or "")
    assert "has no flow project" in (no_part_field.error or "")


@pytest.mark.asyncio
async def test_heat_transfer() -> None:
    adapter = await _block()
    none_yet = await adapter.set_flow_heat_transfer(False)
    await adapter.create_flow_project("Heat")
    bare = await adapter.set_flow_heat_transfer(True)
    made = await adapter.set_flow_heat_transfer(True, r"Metals\Aluminum")
    off = await adapter.set_flow_heat_transfer(False, project="Heat")
    not_bool = await adapter.set_flow_heat_transfer("on")
    bad_name = await adapter.set_flow_heat_transfer(True, "")
    warm = await adapter.add_flow_boundary(
        ["mock:0"], "inlet_velocity", 0.01, None, 300
    )
    cold = await adapter.add_flow_boundary(["mock:1"], "static_pressure", 101325)
    power = await adapter.add_flow_heat_source(["mock:1"], "power", 1.0)
    flux = await adapter.add_flow_heat_source(["mock:1"], "Heat Flux", 500)
    bad_kind = await adapter.add_flow_heat_source(["mock:1"], "glow", 1.0)
    off_part = await adapter.add_flow_heat_source(["mock:99"], "power", 1.0)
    gone = await adapter.add_flow_heat_source(["mock:1"], "power", 1.0, "Nope")
    goal = await adapter.add_flow_goal(["mock:0"], "solid_temperature", "maximum")
    run = await adapter.run_flow_project()
    field = await adapter.get_flow_field(["solid_temperature", "fluid_temperature"])

    assert "has no flow project" in (none_yet.error or "")
    assert "needs a solid_material" in (bare.error or "")
    assert made.data == {
        "project": "Heat",
        "conduction": True,
        "solid_material": r"Pre-Defined\Metals\Aluminum",
    }
    assert off.data["conduction"] is False
    assert not_bool.error == "conduction must be true or false."
    assert "solid_material must name" in (bad_name.error or "")
    assert warm.data["temperature_k"] == 300.0 and "temperature_k" not in cold.data
    assert power.data["name"] == "SS Heat Generation Rate 1"
    assert flux.data["name"] == "SS Surface Heat Generation Rate 2"
    assert "kind must be one of" in (bad_kind.error or "")
    assert off_part.error and "No flow project named 'Nope'" in (gone.error or "")
    assert goal.data["unit"] == "K"
    assert run.data["goals"][0]["value"] == 293.2
    assert field.data["quantities"]["solid_temperature"]["unit"] == "K"


@pytest.mark.asyncio
async def test_heat_transfer_needs_a_part() -> None:
    empty = MockSolidWorksAdapter({})
    await empty.connect()

    heat = await empty.set_flow_heat_transfer(False)
    source = await empty.add_flow_heat_source(["mock:0"], "power", 1.0)

    assert heat.error == "No active model" == source.error


@pytest.mark.asyncio
async def test_external_flow() -> None:
    adapter = await _block()
    none_yet = await adapter.set_flow_mesh(4)
    await adapter.create_flow_project("Drag", "external_air")
    wind = await adapter.set_flow_ambient([0.075, 0, 0])
    warm = await adapter.set_flow_ambient(temperature_k=300, project="Drag")
    bad = await adapter.set_flow_ambient()
    mesh = await adapter.set_flow_mesh(5)
    bad_mesh = await adapter.set_flow_mesh(9)
    gone = await adapter.set_flow_ambient([1, 0, 0], project="Nope")
    drag = await adapter.add_flow_goal(["mock:0"], "force_x")
    ran = await adapter.run_flow_project()

    assert "has no flow project" in (none_yet.error or "")
    assert wind.data["velocity_mps"] == [0.075, 0.0, 0.0]
    assert warm.data["temperature_k"] == 300.0 and warm.data["velocity_mps"][0] == 0.075
    assert "Give velocity_mps" in (bad.error or "")
    assert mesh.data == {"project": "Drag", "level": 5}
    assert "whole number" in (bad_mesh.error or "")
    assert "No flow project named 'Nope'" in (gone.error or "")
    assert drag.data["unit"] == "N" and drag.data["calculate"] is None
    assert ran.data["conditions"] == [] and ran.data["goals"][0]["value"] == 1.05e-6


@pytest.mark.asyncio
async def test_conditions_need_a_part() -> None:
    empty = MockSolidWorksAdapter({})
    await empty.connect()

    ambient = await empty.set_flow_ambient([1, 0, 0])
    mesh = await empty.set_flow_mesh(3)

    assert ambient.error == "No active model" == mesh.error


@pytest.mark.asyncio
async def test_flow_plot(tmp_path) -> None:  # noqa: ANN001
    adapter = await _block()
    out = str(tmp_path / "v.png")
    none_yet = await adapter.export_flow_plot("velocity", "xy", 0, [0, 1, 0, 1], out)
    await adapter.create_flow_project("Pipe")
    await adapter.add_flow_boundary(["mock:0"], "inlet_velocity", 0.01)
    await adapter.add_flow_boundary(["mock:1"], "environment_pressure", 101325)
    await adapter.add_flow_goal(["mock:1"], "volume_flow")
    unsolved = await adapter.export_flow_plot("velocity", "xy", 0, [0, 1, 0, 1], out)
    await adapter.run_flow_project()
    made = await adapter.export_flow_plot("Velocity", "yx", 0, [-6, 6, 0, 200], out, 50)
    bad = await adapter.export_flow_plot("velocity", "ab", 0, [0, 1, 0, 1], out)
    empty = MockSolidWorksAdapter({})
    await empty.connect()
    no_part = await empty.export_flow_plot("velocity", "xy", 0, [0, 1, 0, 1], out)

    assert "has no flow project" in (none_yet.error or "")
    assert "has no results" in (unsolved.error or "")
    assert made.data["plane"] == "xy" and made.data["height"] == 50
    assert open(out, "rb").read(4) == b"\x89PNG"
    assert "plane must be one of" in (bad.error or "")
    assert no_part.error == "No active model"


@pytest.mark.asyncio
async def test_an_assembly_project() -> None:
    adapter = MockSolidWorksAdapter({})
    await adapter.connect()
    await adapter.create_assembly()
    await adapter.create_flow_project("Valve")
    bare = await adapter.add_flow_boundary(["mock:0"], "inlet_velocity", 0.01)
    await adapter.create_drawing()
    drawing = await adapter.run_flow_project()

    assert "component" in (bare.error or "")
    assert "works on a part or an assembly" in (drawing.error or "")


@pytest.mark.asyncio
async def test_lids() -> None:
    adapter = await _block()
    made = await adapter.add_flow_lids([[10, 0, 0], [10, 200, 0]], 2)
    bad = await adapter.add_flow_lids([[10, 0]])
    empty = MockSolidWorksAdapter({})
    await empty.connect()
    none = await empty.add_flow_lids([[10, 0, 0]])
    await empty.create_assembly()
    assembly = await empty.add_flow_lids([[10, 0, 0]])

    assert [lid["face_point_mm"] for lid in made.data["lids"]] == [
        [10.0, 0.0, 0.0],
        [10.0, 200.0, 0.0],
    ]
    assert made.data["lids"][0]["volume_added_mm3"] == 1413.717
    assert "face_points_mm[0]" in (bad.error or "")
    assert none.error == "No active model"
    assert assembly.error == "add_flow_lids works on a part."


@pytest.mark.asyncio
async def test_flow_results_after_a_dimension_change_are_refused(tmp_path) -> None:  # noqa: ANN001
    adapter = MockSolidWorksAdapter({})
    await adapter.connect()
    await adapter.create_part()
    adapter._flow_projects = {
        "Pipe": {
            "name": "Pipe",
            "features": [],
            "goals": [],
            "solved_for": adapter._mock_geometry(),
        }
    }
    fresh = await adapter.get_flow_results()
    await adapter.set_dimension("D1@Boss-Extrude1", 12.5)
    picture = tmp_path / "flow.png"
    stale = [
        await adapter.get_flow_results(),
        await adapter.get_flow_field(),
        await adapter.export_flow_plot(
            "velocity", "xy", 0.0, [0, 10, 0, 10], str(picture)
        ),
    ]

    assert fresh.data["geometry_since_solve"] == "unchanged"
    for refused in stale:
        assert "Flow project 'Pipe' results are out of date" in (refused.error or "")
    assert not picture.exists()
