r"""Internal flow with SOLIDWORKS Flow Simulation (add-flow-simulation), live.

A closed pipe revolved about y: bore D = 10 mm from y = 0 to 200 mm (L =
0.2 m), wall to r = 15 mm, 5 mm end caps; saved first. Water at 20 degC
(mu = 1.0e-3 Pa.s, rho = 998 kg/m^3) through the internal_water template.
The tools go through MCP as an agent would call them:

- project ``Velocity``: 0.01 m/s in on the y = 0 cap's inner face,
  environment pressure 101 325 Pa on the y = 200 cap's; laminar (Re ~ 100),
  so the pressure drop is 32 mu L V / D^2 = 0.64 Pa plus the entrance,
  1.25 rho V^2 / 2 = 0.06 Pa: 0.70 Pa (+-10 %). The outlet volume flow is
  V pi D^2 / 4 = 7.854e-7 m^3/s (+-3 %; leaving is negative);
- project ``Flow``: the same flow given as an inlet volume flow, a static
  pressure outlet and a mass flow goal: the same drop, and rho Q =
  7.84e-4 kg/s out;
- a run with an inlet but no pressure opening is refused before it solves;
- ``get_flow_field`` on ``Velocity``: on the axis at y = 100 and 150 mm the
  pressure falls between them by the developed gradient, 32 mu V / D^2 x
  0.05 m = 0.16 Pa (+-15 %; read 0.155). The centre velocity of developed
  laminar flow is twice the mean, but the default mesh has about five cells
  across the bore and flattens the profile: it read 0.0170 and 0.0186 m/s,
  so the check is 1.6 to 2.05 times the mean and rising along the pipe. A
  point in the wall is outside the fluid;
- nothing Flow Simulation logs reaches this process's standard output (an
  MCP server's protocol channel): listing or loading result files starts a
  native logger, so that happens in a child process;
- ``export_flow_plot`` draws the velocity on the xy plane through the axis:
  a PNG whose maximum matches the field's, about 80 % of it fluid (the
  10 mm bore across a 12 mm wide frame).

Run with::

    powershell -ExecutionPolicy Bypass -File tests\scripts\live_demo.ps1 `
        -Test tests/live/test_live_sw_flow_simulation.py::test_laminar_pipe_flow

Collected only with ``SOLIDWORKS_MCP_RUN_REAL_INTEGRATION=1`` on Windows (see
``tests/live/conftest.py``).
"""

from __future__ import annotations

import math

import pytest

from tests.live.test_live_sw_static_simulation import _ok, _part_template, _tools

_MU, _RHO = 1.0e-3, 998.0
_D, _L, _V = 0.01, 0.2, 0.01
_INLET, _OUTLET = [2.0, 0.0, 1.0], [2.0, 200.0, 1.0]
_OUTLINE = [(0, -5), (15, -5), (15, 205), (0, 205), (0, 200), (5, 200), (5, 0), (0, 0)]


def _goal(goals: list[dict], words: str) -> float:
    return next(g["value"] for g in goals if words in g["name"])


async def _pipe(scratch, tmp_path, name):  # noqa: ANN001, ANN202
    """The closed pipe, saved; the tools."""
    from solidworks_mcp.adapters.base import RevolveParameters

    adapter = scratch.adapter
    tools = await _tools(adapter)
    assert (await adapter.create_part(template=_part_template())).is_success
    assert (await adapter.create_sketch("Front")).is_success
    assert (await adapter.add_centerline(0, -20, 0, 220)).is_success
    for (x1, y1), (x2, y2) in zip(_OUTLINE, _OUTLINE[1:] + _OUTLINE[:1], strict=True):
        assert (await adapter.add_line(x1, y1, x2, y2)).is_success
    assert (await adapter.exit_sketch()).is_success
    assert (await adapter.create_revolve(RevolveParameters(angle=360))).is_success
    path = str(tmp_path / f"{name}.SLDPRT")
    scratch.written_files.append(path)
    assert (await adapter.save_file(path)).is_success
    return tools


@pytest.mark.asyncio
async def test_laminar_pipe_flow(scratch, tmp_path, capfd):
    tools = await _pipe(scratch, tmp_path, "flow_pipe")
    boundary, goal = tools["add_flow_boundary"], tools["add_flow_goal"]

    await _ok(tools["create_flow_project"], {"name": "Velocity"}, "project")
    inlet = await _ok(
        boundary,
        {"faces": [_INLET], "condition": "inlet_velocity", "value": _V},
        "inlet 0.01 m/s",
    )
    refused = await tools["run_flow_project"]({})
    await _ok(
        boundary,
        {"faces": [_OUTLET], "condition": "environment_pressure", "value": 101325},
        "outlet at 1 atm",
    )
    await _ok(goal, {"faces": [_INLET], "parameter": "static_pressure"}, "p in")
    await _ok(goal, {"faces": [_OUTLET], "parameter": "static_pressure"}, "p out")
    await _ok(goal, {"faces": [_OUTLET], "parameter": "volume_flow"}, "Q out")
    velocity = await _ok(tools["run_flow_project"], {}, "solve Velocity")

    area = math.pi * _D**2 / 4
    await _ok(tools["create_flow_project"], {"name": "Flow"}, "project 2")
    await _ok(
        boundary,
        {
            "faces": [_INLET],
            "condition": "inlet_volume_flow",
            "value": _V * area,
            "project": "Flow",
        },
        "inlet volume flow",
    )
    await _ok(
        boundary,
        {
            "faces": [_OUTLET],
            "condition": "static_pressure",
            "value": 101325,
            "project": "Flow",
        },
        "outlet static pressure",
    )
    for face, parameter in ((_INLET, "static_pressure"), (_OUTLET, "static_pressure")):
        await _ok(
            goal, {"faces": [face], "parameter": parameter, "project": "Flow"}, "p"
        )
    await _ok(
        goal,
        {"faces": [_OUTLET], "parameter": "mass_flow", "project": "Flow"},
        "mass out",
    )
    flow = await _ok(tools["run_flow_project"], {"project": "Flow"}, "solve Flow")
    again = await _ok(tools["get_flow_results"], {"project": "Velocity"}, "read again")
    field = await _ok(
        tools["get_flow_field"],
        {
            "quantities": ["velocity", "pressure"],
            "points_mm": [[0, 100, 0], [0, 150, 0], [10, 100, 0]],
            "project": "Velocity",
        },
        "axis and wall",
    )

    hand_drop = 32 * _MU * _L * _V / _D**2 + 1.25 * _RHO * _V**2 / 2
    pressures = [g["value"] for g in velocity["goals"] if g["unit"] == "Pa"]
    assert inlet["value"] == pytest.approx(_V) and inlet["unit"] == "m/s"
    assert refused["status"] == "error" and refused["error_type"] == "invalid_input"
    assert pressures[0] - pressures[1] == pytest.approx(hand_drop, rel=0.10)
    assert _goal(velocity["goals"], "Volume Flow") == pytest.approx(
        -_V * area, rel=0.03
    )
    drop = [g["value"] for g in flow["goals"] if g["unit"] == "Pa"]
    assert drop[0] - drop[1] == pytest.approx(hand_drop, rel=0.10)
    assert _goal(flow["goals"], "Mass Flow") == pytest.approx(
        -_RHO * _V * area, rel=0.03
    )
    assert again["goals"] == velocity["goals"]
    picture = str(tmp_path / "pipe_velocity.png")
    plot = await _ok(
        tools["export_flow_plot"],
        {
            "quantity": "velocity",
            "plane": "xy",
            "offset_mm": 0,
            "bounds_mm": [-6, 6, -2, 202],
            "output_path": picture,
            "pixels": 120,
            "project": "Velocity",
        },
        "velocity map",
    )
    leaked = capfd.readouterr().out
    assert "global objects" not in leaked and "Loading fld" not in leaked
    with open(picture, "rb") as handle:
        assert handle.read(4)[1:] == b"PNG"
    assert plot["max"] == pytest.approx(field["quantities"]["velocity"]["max"], rel=0.1)
    assert 0.6 < plot["in_fluid_fraction"] < 0.95
    mid, late, wall = field["points"]
    assert 1.6 * _V < mid["velocity"] < late["velocity"] < 2.05 * _V
    gradient = 32 * _MU * _V / _D**2
    assert mid["pressure"] - late["pressure"] == pytest.approx(
        gradient * 0.05, rel=0.15
    )
    assert wall["in_fluid"] is False and wall["velocity"] is None
    assert late["velocity"] <= field["quantities"]["velocity"]["max"] < 2.05 * _V


_CP = 4180.0  # water at 300 K, J/kg.K


@pytest.mark.asyncio
async def test_heated_pipe(scratch, tmp_path, capfd):
    """Water in at 300 K, 1 W on the outer face of an aluminium pipe.

    With conduction in the solid, all of it reaches the water (the outer
    faces are otherwise insulated): the outlet's bulk temperature rises by
    P / (m cp) with m the solved mass flow (+-8 %; the probe read 0.294 K
    against 0.309 K: some heat conducts back out through the inlet).
    """
    tools = await _pipe(scratch, tmp_path, "flow_heat")
    boundary, goal = tools["add_flow_boundary"], tools["add_flow_goal"]

    await _ok(tools["create_flow_project"], {"name": "Heat"}, "project")
    warm = await _ok(
        boundary,
        {
            "faces": [_INLET],
            "condition": "inlet_velocity",
            "value": _V,
            "temperature_k": 300,
        },
        "inlet at 300 K",
    )
    await _ok(
        boundary,
        {"faces": [_OUTLET], "condition": "environment_pressure", "value": 101325},
        "outlet",
    )
    refused = await tools["set_flow_heat_transfer"]({"conduction": True})
    heat = await _ok(
        tools["set_flow_heat_transfer"],
        {"conduction": True, "solid_material": r"Metals\Aluminum"},
        "conduction, aluminium",
    )
    source = await _ok(
        tools["add_flow_heat_source"],
        {"faces": [[15.0, 100.0, 0.0]], "kind": "power", "value": 1.0},
        "1 W on the outside",
    )
    for face, label in ((_OUTLET, "T out"), (_INLET, "T in")):
        await _ok(
            goal,
            {"faces": [face], "parameter": "temperature", "calculate": "bulk_average"},
            label,
        )
    await _ok(goal, {"faces": [_OUTLET], "parameter": "mass_flow"}, "m out")
    await _ok(
        goal,
        {
            "faces": [[15.0, 100.0, 0.0]],
            "parameter": "solid_temperature",
            "calculate": "maximum",
        },
        "wall max",
    )
    solved = await _ok(tools["run_flow_project"], {}, "solve")
    field = await _ok(
        tools["get_flow_field"],
        {"quantities": ["solid_temperature", "fluid_temperature"]},
        "temperatures",
    )

    goals = solved["goals"]
    t_out = _goal(goals, "Temperature (Fluid) 1")
    t_in = _goal(goals, "Temperature (Fluid) 2")
    mass = abs(_goal(goals, "Mass Flow"))
    wall = _goal(goals, "Temperature (Solid)")
    assert warm["temperature_k"] == 300.0
    assert refused["status"] == "error" and refused["error_type"] == "invalid_input"
    assert heat["solid_material"] == r"Pre-Defined\Metals\Aluminum"
    assert source["value"] == 1.0 and source["unit"] == "W"
    assert t_in == pytest.approx(300.0, abs=1e-3)
    assert t_out - t_in == pytest.approx(1.0 / (mass * _CP), rel=0.08)
    assert wall > t_out
    assert field["quantities"]["solid_temperature"]["max"] == pytest.approx(
        wall, abs=0.05
    )
    leaked = capfd.readouterr().out
    assert "global objects" not in leaked and "Loading fld" not in leaked


_EXTERNAL_AIR = (
    r"C:\ProgramData\COSMOS Applications\Flow Simulation 2025\template\external_air.fwp"
)


@pytest.mark.asyncio
async def test_sphere_drag(scratch, tmp_path, capfd):
    """Air at 0.075 m/s past a 20 mm sphere (Re 99), an external project.

    Needs the ``external_air`` template (made once in the Flow Simulation
    wizard: external, air; Project > Create Template). Schiller-Naumann
    gives Cd = 24 / Re (1 + 0.15 Re^0.687) = 1.097 and a drag of 1.167e-6 N;
    the default mesh read about 10 % less (1.037e-6; 1.047e-6 at level 5),
    so the check is +-15 %. The side force is near zero.
    """
    import math
    import os

    from solidworks_mcp.adapters.base import RevolveParameters

    if not os.path.exists(_EXTERNAL_AIR):
        pytest.skip("No external_air Flow Simulation template on this machine.")
    adapter = scratch.adapter
    tools = await _tools(adapter)
    assert (await adapter.create_part(template=_part_template())).is_success
    assert (await adapter.create_sketch("Front")).is_success
    assert (await adapter.add_centerline(0, -15, 0, 15)).is_success
    assert (await adapter.add_arc_3_point([0, -10], [0, 10], [10, 0])).is_success
    assert (await adapter.add_line(0, 10, 0, -10)).is_success
    assert (await adapter.exit_sketch()).is_success
    assert (await adapter.create_revolve(RevolveParameters(angle=360))).is_success
    path = str(tmp_path / "sphere.SLDPRT")
    scratch.written_files.append(path)
    assert (await adapter.save_file(path)).is_success
    face = [[10.0, 0.0, 0.0]]
    velocity, nu, rho, diameter = 0.075, 1.516e-5, 1.204, 0.02

    await _ok(
        tools["create_flow_project"],
        {"name": "Drag", "template": "external_air"},
        "external project",
    )
    wind = await _ok(
        tools["set_flow_ambient"], {"velocity_mps": [velocity, 0, 0]}, "wind"
    )
    mesh = await _ok(tools["set_flow_mesh"], {"level": 3}, "mesh level")
    await _ok(tools["add_flow_goal"], {"faces": face, "parameter": "force_x"}, "drag")
    await _ok(tools["add_flow_goal"], {"faces": face, "parameter": "force_y"}, "side")
    solved = await _ok(tools["run_flow_project"], {}, "solve")

    reynolds = velocity * diameter / nu
    cd = 24 / reynolds * (1 + 0.15 * reynolds**0.687)
    hand = cd * rho * velocity**2 / 2 * math.pi * diameter**2 / 4
    drag = _goal(solved["goals"], "Force (X)")
    side = _goal(solved["goals"], "Force (Y)")
    assert wind["velocity_mps"] == [velocity, 0.0, 0.0] and mesh["level"] == 3
    assert solved["conditions"] == []
    assert drag == pytest.approx(hand, rel=0.15)
    assert abs(side) < 0.05 * drag
    leaked = capfd.readouterr().out
    assert "global objects" not in leaked and "Loading fld" not in leaked


@pytest.mark.asyncio
async def test_pipe_in_an_assembly(scratch, tmp_path, capfd):
    """The same laminar pipe, inserted into an assembly: faces by component.

    The project, its boundaries and goals sit on the assembly; faces are
    ``{"component", "point_mm"}`` in the part's own coordinates. The drop is
    the part's, 0.70 Pa (+-10 %).
    """
    from tests.live.test_live_sw_assembly_simulation import _assembly_template

    await _pipe(scratch, tmp_path, "flow_pipe")
    adapter = scratch.adapter
    part = str(tmp_path / "flow_pipe.SLDPRT")
    assert (await adapter.create_assembly(template=_assembly_template())).is_success
    inserted = await adapter.insert_component(part, 0.0, 0.0, 0.0)
    assert inserted.is_success, inserted.error
    name = inserted.data["component"]
    assembly = str(tmp_path / "flow_assembly.SLDASM")
    scratch.written_files.append(assembly)
    assert (await adapter.save_file(assembly)).is_success
    tools = await _tools(adapter)
    inlet = {"component": name, "point_mm": _INLET}
    outlet = {"component": name, "point_mm": _OUTLET}

    await _ok(tools["create_flow_project"], {"name": "Assembly"}, "project")
    await _ok(
        tools["add_flow_boundary"],
        {"faces": [inlet], "condition": "inlet_velocity", "value": _V},
        "inlet",
    )
    await _ok(
        tools["add_flow_boundary"],
        {"faces": [outlet], "condition": "environment_pressure", "value": 101325},
        "outlet",
    )
    for face in (inlet, outlet):
        await _ok(
            tools["add_flow_goal"],
            {"faces": [face], "parameter": "static_pressure"},
            "p",
        )
    bare = await tools["add_flow_goal"]({"faces": [_INLET], "parameter": "velocity"})
    solved = await _ok(tools["run_flow_project"], {}, "solve")

    pressures = [g["value"] for g in solved["goals"] if g["unit"] == "Pa"]
    hand = 32 * _MU * _L * _V / _D**2 + 1.25 * _RHO * _V**2 / 2
    assert bare["status"] == "error" and "component" in bare["message"]
    assert pressures[0] - pressures[1] == pytest.approx(hand, rel=0.10)
    leaked = capfd.readouterr().out
    assert "global objects" not in leaked and "Loading fld" not in leaked


@pytest.mark.asyncio
async def test_open_tube_closed_with_lids(scratch, tmp_path, capfd):
    """An open tube (bore 10 mm, 200 mm) closed by add_flow_lids, then solved.

    Each lid covers its ring-shaped end face and grows outward 3 mm: one body,
    pi 15^2 3 = 2120.6 mm^3 more each. The lids' inner faces carry the inlet
    and the opening, and the drop is the capped pipe's, 0.70 Pa (+-10 %).
    """
    import math

    from solidworks_mcp.adapters.base import RevolveParameters

    adapter = scratch.adapter
    tools = await _tools(adapter)
    assert (await adapter.create_part(template=_part_template())).is_success
    assert (await adapter.create_sketch("Front")).is_success
    assert (await adapter.add_centerline(0, -20, 0, 220)).is_success
    tube = [(5, 0), (15, 0), (15, 200), (5, 200)]
    for (x1, y1), (x2, y2) in zip(tube, tube[1:] + tube[:1], strict=True):
        assert (await adapter.add_line(x1, y1, x2, y2)).is_success
    assert (await adapter.exit_sketch()).is_success
    assert (await adapter.create_revolve(RevolveParameters(angle=360))).is_success
    path = str(tmp_path / "open_tube.SLDPRT")
    scratch.written_files.append(path)
    assert (await adapter.save_file(path)).is_success

    curved = await tools["add_flow_lids"]({"face_points_mm": [[15, 100, 0]]})
    lids = await _ok(
        tools["add_flow_lids"],
        {"face_points_mm": [[10, 0, 0], [10, 200, 0]], "thickness_mm": 3},
        "two lids",
    )
    await _ok(tools["create_flow_project"], {"name": "Lidded"}, "project")
    await _ok(
        tools["add_flow_boundary"],
        {"faces": [_INLET], "condition": "inlet_velocity", "value": _V},
        "inlet on the lid",
    )
    await _ok(
        tools["add_flow_boundary"],
        {"faces": [_OUTLET], "condition": "environment_pressure", "value": 101325},
        "opening on the lid",
    )
    for face in (_INLET, _OUTLET):
        await _ok(
            tools["add_flow_goal"],
            {"faces": [face], "parameter": "static_pressure"},
            "p",
        )
    solved = await _ok(tools["run_flow_project"], {}, "solve")

    pressures = [g["value"] for g in solved["goals"] if g["unit"] == "Pa"]
    hand = 32 * _MU * _L * _V / _D**2 + 1.25 * _RHO * _V**2 / 2
    assert curved["status"] == "error" and curved["error_type"] == "invalid_input"
    for lid in lids["lids"]:
        assert lid["volume_added_mm3"] == pytest.approx(math.pi * 15**2 * 3, rel=1e-3)
    assert pressures[0] - pressures[1] == pytest.approx(hand, rel=0.10)
    leaked = capfd.readouterr().out
    assert "global objects" not in leaked and "Loading fld" not in leaked
