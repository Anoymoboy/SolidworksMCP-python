"""Symmetry fixtures and torques (add-simulation-setup-controls), on real SolidWorks.

Plain Carbon Steel parts along +X (sketched on the Right Plane), through the
MCP tools as an agent would call them:

- a 20 x 20 x 200 mm cantilever with 100 N on its tip, and its lengthwise
  half (10 x 20) with a symmetry fixture on the cut face and 50 N: the tip
  displacements agree within 2 %;
- a 20 mm shaft, 200 mm long, fixed at one end with 100 N·m on its
  cylindrical face (a torque spread along the length): the end's twist at
  the surface within 5 % of T L / (2 G J) x r and the peak von Mises within
  5 % of sqrt(3) x 16 T / (pi d^3); the same torque about a named axis
  gives the same twist; a symmetry fixture on the cylinder and a torque on
  a flat face are refused;
- a 10 x 10 x 100 mm bar with two 1000 N end loads: `list_study_setup`
  names them, `remove_study_item` removes one (results then stale) and
  refuses an unknown name, and the next solve's reaction is 1000 N
  within 0.5 %;
- a 100 x 40 x 5 mm plate with an 8 mm hole pulled with 1000 N: a 0.5 mm
  mesh control on the hole doubles the elements and brings the peak von
  Mises within 5 % of Kt x the net-section stress (Kt 2.51 for d/W 0.2); a
  control on the hole's rim edge also refines; a size not below the global
  one is refused;
- the 10 x 10 x 100 mm bar under 1000 N, probed at x = 50 and 100: `ux`
  within 3 % of F x / (E A) and von Mises within 3 % of F / A; a point off
  the model is refused; the twisted shaft's surface stress at mid-length
  within 5 % of the hand value for half the torque;
- a steel and an aluminium bar bonded end to end: `component_stress` has
  both, the aluminium moves more, and each bar probed at its middle reads
  F / A within 5 %.

Run one with::

    powershell -ExecutionPolicy Bypass -File tests\\scripts\\live_demo.ps1 `
        -Test tests/live/test_live_sw_setup_controls.py::test_half_model_matches_the_whole

Collected only with ``SOLIDWORKS_MCP_RUN_REAL_INTEGRATION=1`` on Windows (see
``tests/live/conftest.py``); needs a licence that includes Simulation.
"""

from __future__ import annotations

import math
from typing import Any

import pytest

from tests.live.evidence import evidence
from tests.live.test_live_sw_static_simulation import (
    _bar as _axial_bar,
)
from tests.live.test_live_sw_static_simulation import _ok, _part_template, _tools

_E, _NU = 210000.0, 0.28  # MPa, Plain Carbon Steel in the SOLIDWORKS library
_G = _E / (2 * (1 + _NU))
_LENGTH = 200.0  # mm
_D, _TORQUE = 20.0, 100.0  # mm, N·m
_J = math.pi * _D**4 / 32
# A torque spread evenly along the shaft: the end turns T L / (2 G J).
_TWIST_MM = _TORQUE * 1000.0 * _LENGTH / (2 * _G * _J) * (_D / 2)  # 0.0776
_SHEAR_VM = math.sqrt(3) * 16 * _TORQUE * 1000.0 / (math.pi * _D**3)  # 110.3


async def _bar(adapter: Any, tools: dict[str, Any], half: bool) -> dict[str, Any]:
    """A 20 x 20 (or 10 x 20 half) x 200 bar; its end faces and cut face."""
    from solidworks_mcp.adapters.base import ExtrusionParameters

    assert (await adapter.create_part(template=_part_template())).is_success
    assert (await adapter.create_sketch("Right")).is_success
    assert (await adapter.add_rectangle(-10, -10, 0 if half else 10, 10)).is_success
    assert (await adapter.exit_sketch()).is_success
    assert (
        await adapter.create_extrusion(ExtrusionParameters(depth=_LENGTH))
    ).is_success
    faces = (await tools["list_faces"]({"surface_type": ["plane"]}))["data"]["faces"]
    ends = sorted(
        (f for f in faces if abs(f["normal"][0]) == 1.0),
        key=lambda f: f["box_mm"]["min"][0],
    )
    cut = [
        f
        for f in faces
        if abs(f["normal"][2]) == 1.0
        and f["box_mm"]["min"][2] == pytest.approx(0.0, abs=1e-6)
        and f["box_mm"]["max"][2] == pytest.approx(0.0, abs=1e-6)
    ]
    return {"fixed": ends[0]["face_id"], "tip": ends[1]["face_id"], "cut": cut}


@pytest.mark.asyncio
async def test_half_model_matches_the_whole(scratch):
    adapter = scratch.adapter
    tools = await _tools(adapter)

    tips: dict[str, float] = {}
    for label, half in (("whole", False), ("half", True)):
        bar = await _bar(adapter, tools, half)
        await _ok(tools["create_study"], {"name": label})
        await _ok(tools["set_study_material"], {"material_name": "Plain Carbon Steel"})
        await _ok(tools["add_fixture"], {"faces": [bar["fixed"]]})
        if half:
            assert len(bar["cut"]) == 1, bar
            sym = await _ok(
                tools["add_fixture"],
                {"faces": [bar["cut"][0]["face_id"]], "fixture_type": "symmetry"},
                "add_fixture symmetry",
            )
            assert sym["fixture_type"] == "symmetry" and sym["name"] == "Symmetry-1"
        await _ok(
            tools["add_load"],
            {
                "faces": [bar["tip"]],
                "load_type": "force",
                "value": 50 if half else 100,
                "direction": "Top Plane",
                "reverse": True,
            },
        )
        await _ok(tools["run_study"])
        results = await _ok(tools["get_study_results"], label=f"results {label}")
        tips[label] = results["displacement_mm"]["max_resultant"]["value"]

    evidence(
        "tip displacement", {**tips, "difference": tips["half"] / tips["whole"] - 1}
    )
    assert tips["half"] == pytest.approx(tips["whole"], rel=0.02)


@pytest.mark.asyncio
async def test_torque_twists_a_shaft(scratch):
    from solidworks_mcp.adapters.base import ExtrusionParameters

    adapter = scratch.adapter
    tools = await _tools(adapter)
    assert (await adapter.create_part(template=_part_template())).is_success
    assert (await adapter.create_sketch("Right")).is_success
    assert (await adapter.add_circle(0, 0, _D / 2)).is_success
    assert (await adapter.exit_sketch()).is_success
    assert (
        await adapter.create_extrusion(ExtrusionParameters(depth=_LENGTH))
    ).is_success
    listed = (await tools["list_faces"]({}))["data"]["faces"]
    cylinder = next(f["face_id"] for f in listed if f["surface"] == "cylinder")
    ends = sorted(
        (f for f in listed if f["surface"] == "plane"),
        key=lambda f: f["box_mm"]["min"][0],
    )

    await _ok(tools["create_study"], {"name": "Torque"})
    await _ok(tools["set_study_material"], {"material_name": "Plain Carbon Steel"})
    await _ok(tools["add_fixture"], {"faces": [ends[0]["face_id"]]})
    # errors: symmetry on a cylinder, a torque on a flat face
    curved = await tools["add_fixture"](
        {"faces": [cylinder], "fixture_type": "symmetry"}
    )
    evidence("symmetry on the cylinder", curved)
    assert curved["status"] == "error" and "needs plane faces" in curved["message"]
    flat = await tools["add_load"](
        {"faces": [ends[1]["face_id"]], "load_type": "torque", "value": _TORQUE}
    )
    evidence("torque on a flat face", flat)
    assert flat["status"] == "error" and "cylindrical faces" in flat["message"]

    torque = await _ok(
        tools["add_load"],
        {"faces": [cylinder], "load_type": "torque", "value": _TORQUE},
        "add_load torque",
    )
    assert torque["name"] == "Torque-1" and torque["units"] == "N·m"
    assert torque["axis"]["created"] is True
    axis = torque["axis"]["axis_direction"]
    assert abs(axis[0]) == pytest.approx(1.0)
    await _ok(tools["run_study"])
    results = await _ok(tools["get_study_results"], label="results torque")
    twist = results["displacement_mm"]["max_resultant"]["value"]
    peak = results["von_mises_mpa"]["max"]["value"]
    evidence(
        "torque",
        {
            "twist_mm": twist,
            "hand_mm": _TWIST_MM,
            "vm_mpa": peak,
            "hand_mpa": _SHEAR_VM,
        },
    )
    assert twist == pytest.approx(_TWIST_MM, rel=0.05)
    assert peak == pytest.approx(_SHEAR_VM, rel=0.05)
    # spread along the shaft, half the torque passes mid-length
    probed = await _ok(
        tools["probe_study_results"],
        {"points": [[_LENGTH / 2, _D / 2, 0.0]]},
        "probe_study_results mid-length surface",
    )
    assert probed["points"][0]["von_mises_mpa"] == pytest.approx(
        _SHEAR_VM / 2, rel=0.05
    )

    # the same torque about the axis the first one created, by name
    await _ok(tools["create_study"], {"name": "Named"})
    await _ok(tools["add_fixture"], {"faces": [ends[0]["face_id"]]})
    named = await _ok(
        tools["add_load"],
        {
            "faces": [cylinder],
            "load_type": "torque",
            "value": _TORQUE,
            "axis": torque["axis"]["name"],
        },
        "add_load torque about a named axis",
    )
    assert named["axis"]["created"] is False
    await _ok(tools["run_study"], {"study": "Named"})
    again = await _ok(tools["get_study_results"], {"study": "Named"})
    assert again["displacement_mm"]["max_resultant"]["value"] == pytest.approx(
        twist, rel=0.01
    )


@pytest.mark.asyncio
async def test_remove_a_load_by_name(scratch):
    adapter = scratch.adapter
    tools = await _tools(adapter)
    fixed_end, free_end = await _axial_bar(adapter, tools)
    await _ok(tools["create_study"], {"name": "Replace"})
    await _ok(tools["set_study_material"], {"material_name": "Plain Carbon Steel"})
    await _ok(tools["add_fixture"], {"faces": [fixed_end]})
    for _ in range(2):
        await _ok(
            tools["add_load"],
            {"faces": [free_end], "load_type": "force", "value": 1000},
        )
    listed = await _ok(tools["list_study_setup"], label="list_study_setup")
    names = [(i["name"], i["kind"], i["type"]) for i in listed["items"]]
    assert names == [
        ("Fixed-1", "fixture", "fixed"),
        ("Force-1", "load", "force"),
        ("Force-2", "load", "force"),
    ]
    await _ok(tools["run_study"])
    both = await _ok(tools["get_study_results"])
    assert abs(both["reaction_force_n"]["x"]) == pytest.approx(2000.0, rel=0.005)

    unknown = await tools["remove_study_item"]({"name": "Force-9"})
    evidence("remove_study_item Force-9", unknown)
    assert unknown["status"] == "error" and "Force-1, Force-2" in unknown["message"]
    removed = await _ok(
        tools["remove_study_item"], {"name": "Force-2"}, "remove_study_item"
    )
    assert removed["results_stale"] is True
    assert removed["counts"]["load"] == 1

    await _ok(tools["run_study"])
    one = await _ok(tools["get_study_results"], label="results after removal")
    reaction = abs(one["reaction_force_n"]["x"])
    evidence("reaction", {"before_n": both["reaction_force_n"], "after_n": reaction})
    assert reaction == pytest.approx(1000.0, rel=0.005)


_KT_PEAK = 2.51 * 1000.0 / ((40.0 - 8.0) * 5.0)  # 15.69 MPa


@pytest.mark.asyncio
async def test_mesh_control_at_a_hole(scratch):
    from solidworks_mcp.adapters.base import ExtrusionParameters

    adapter = scratch.adapter
    tools = await _tools(adapter)
    assert (await adapter.create_part(template=_part_template())).is_success
    assert (await adapter.create_sketch("Front")).is_success
    assert (await adapter.add_rectangle(-50, -20, 50, 20)).is_success
    assert (await adapter.add_circle(0, 0, 4)).is_success
    assert (await adapter.exit_sketch()).is_success
    assert (await adapter.create_extrusion(ExtrusionParameters(depth=5))).is_success

    await _ok(tools["create_study"], {"name": "Hole"})
    await _ok(tools["set_study_material"], {"material_name": "Plain Carbon Steel"})
    await _ok(tools["add_fixture"], {"faces": [[-50.0, 0.0, 2.5]]})
    await _ok(
        tools["add_load"],
        {
            "faces": [[50.0, 0.0, 2.5]],
            "load_type": "force",
            "value": 1000,
            "reverse": True,
        },
    )
    coarse = await _ok(tools["mesh_study"], label="mesh_study default")
    await _ok(tools["run_study"])
    before = await _ok(tools["get_study_results"])

    big = await tools["add_mesh_control"](
        {"faces": [[4.0, 0.0, 2.5]], "element_size_mm": 50}
    )
    evidence("add_mesh_control too large", big)
    assert big["status"] == "error" and "global element size" in big["message"]
    control = await _ok(
        tools["add_mesh_control"],
        {"faces": [[4.0, 0.0, 2.5]], "element_size_mm": 0.5},
        "add_mesh_control",
    )
    assert control["element_size_mm"] == pytest.approx(0.5)
    assert control["ratio"] == pytest.approx(1.5)
    fine = await _ok(tools["mesh_study"], label="mesh_study with the control")
    assert fine["mesh_controls"][0]["name"] == control["name"]
    await _ok(tools["run_study"])
    after = await _ok(tools["get_study_results"])
    peaks = {
        "elements": [coarse["element_count"], fine["element_count"]],
        "peak_mpa": [
            before["von_mises_mpa"]["max"]["value"],
            after["von_mises_mpa"]["max"]["value"],
        ],
        "hand_mpa": _KT_PEAK,
    }
    evidence("hole", peaks)
    assert fine["element_count"] > 1.5 * coarse["element_count"]
    assert peaks["peak_mpa"][1] == pytest.approx(_KT_PEAK, rel=0.05)

    # the same refinement on the hole's rim edge, in a second study
    await _ok(tools["create_study"], {"name": "Rim"})
    await _ok(tools["add_fixture"], {"faces": [[-50.0, 0.0, 2.5]]})
    await _ok(
        tools["add_load"],
        {
            "faces": [[50.0, 0.0, 2.5]],
            "load_type": "force",
            "value": 1000,
            "reverse": True,
        },
    )
    rim = await _ok(
        tools["add_mesh_control"],
        {"edges": [[4.0, 0.0, 5.0]], "element_size_mm": 0.5},
        "add_mesh_control on an edge",
    )
    assert rim["edges"][0]["curve"] == "circular"
    assert rim["edges"][0]["radius_mm"] == pytest.approx(4.0)
    edged = await _ok(tools["mesh_study"], {"study": "Rim"})
    assert edged["element_count"] > coarse["element_count"]


_E_STEEL = 210000.0


@pytest.mark.asyncio
async def test_probe_an_axial_bar(scratch):
    adapter = scratch.adapter
    tools = await _tools(adapter)
    fixed_end, free_end = await _axial_bar(adapter, tools)
    await _ok(tools["create_study"], {"name": "Probe"})
    await _ok(tools["set_study_material"], {"material_name": "Plain Carbon Steel"})
    await _ok(tools["add_fixture"], {"faces": [fixed_end]})
    await _ok(
        tools["add_load"], {"faces": [free_end], "load_type": "force", "value": 1000}
    )
    await _ok(tools["run_study"])

    probed = await _ok(
        tools["probe_study_results"],
        {"points": [[50.0, 5.0, 0.0], [100.0, 0.0, 0.0]]},
        "probe_study_results",
    )
    middle, end = probed["points"]
    hand = {x: 1000.0 * x / (_E_STEEL * 100.0) for x in (50.0, 100.0)}
    evidence(
        "probe vs hand",
        {
            "ux_mm": [middle["displacement_mm"]["ux"], end["displacement_mm"]["ux"]],
            "hand_mm": [-hand[50.0], -hand[100.0]],
            "von_mises_mpa": middle["von_mises_mpa"],
            "distance_mm": [middle["distance_mm"], end["distance_mm"]],
        },
    )
    assert middle["displacement_mm"]["ux"] == pytest.approx(-hand[50.0], rel=0.03)
    assert end["displacement_mm"]["ux"] == pytest.approx(-hand[100.0], rel=0.03)
    assert middle["von_mises_mpa"] == pytest.approx(10.0, rel=0.03)

    off = await tools["probe_study_results"]({"points": [[500.0, 500.0, 500.0]]})
    evidence("probe off the model", off)
    assert off["status"] == "error" and "[500.0, 500.0, 500.0]" in off["message"]


@pytest.mark.asyncio
async def test_component_stress_of_a_bonded_pair(scratch, tmp_path):
    from tests.live.test_live_sw_assembly_simulation import (
        _assembly_template,
    )
    from tests.live.test_live_sw_assembly_simulation import _bar as _saved_bar

    adapter = scratch.adapter
    tools = await _tools(adapter)
    paths = [str(tmp_path / "steel_bar.SLDPRT"), str(tmp_path / "alu_bar.SLDPRT")]
    scratch.written_files.extend(paths)
    for path in paths:
        await _saved_bar(adapter, path)
    assert (await adapter.create_assembly(template=_assembly_template())).is_success
    names = []
    for path, x in zip(paths, (0.0, 50.0), strict=True):
        inserted = await adapter.insert_component(path, x, 0.0, 0.0)
        assert inserted.is_success, inserted.error
        names.append(inserted.data["component"])
    steel, alu = names
    await _ok(tools["create_study"], {"name": "Pair"})
    await _ok(
        tools["set_study_material"],
        {"material_name": "Plain Carbon Steel", "component": steel},
    )
    await _ok(
        tools["set_study_material"], {"material_name": "6061 Alloy", "component": alu}
    )
    await _ok(
        tools["add_fixture"],
        {"faces": [{"component": steel, "point_mm": [0.0, 0.0, 0.0]}]},
    )
    await _ok(
        tools["add_load"],
        {
            "faces": [{"component": alu, "point_mm": [50.0, 0.0, 0.0]}],
            "load_type": "force",
            "value": 1000,
        },
    )
    await _ok(tools["run_study"])
    results = await _ok(tools["get_study_results"], label="get_study_results")

    rows = {r["component"]: r for r in results["component_stress"]}
    evidence("component_stress", results["component_stress"])
    assert set(rows) == {steel, alu}
    assert rows[alu]["displacement_max_mm"] > rows[steel]["displacement_max_mm"]
    top = max(r["von_mises_max_mpa"]["value"] for r in rows.values())
    assert top == pytest.approx(results["von_mises_mpa"]["max"]["value"], rel=1e-3)
    probed = await _ok(
        tools["probe_study_results"],
        {
            "points": [
                {"component": steel, "point_mm": [25.0, 5.0, 0.0]},
                {"component": alu, "point_mm": [25.0, 5.0, 0.0]},
            ]
        },
        "probe each bar at its middle",
    )
    for row in probed["points"]:
        assert row["von_mises_mpa"] == pytest.approx(10.0, rel=0.05)
