"""Simulation benchmark setups (hinge, remote load, H-adaptive, solid copy) on real SolidWorks.

Two checks, through the MCP tools as an agent would call them:

- ``test_rod_remote_load_h_adaptive_and_solid_copy`` builds a 10 mm rod along
  +X, copies it with ``create_solid_copy`` (Parasolid round trip), fixes the
  x = 0 end and hangs a distributed remote load of (0, -100, 0) N at
  (150, 0, 0) mm on the free end. The summed reactions must balance the load
  (SOLIDWORKS does not read remote-load settings back, so this is the
  check). A second study is H-adaptive (set up and listed, not solved: an
  H-adaptive solve of this slender rod took 20 minutes on SOLIDWORKS 2025),
  takes a hinge on the cylinder and refuses a roller on it.
- ``test_simulation_sim1`` reproduces benchmark question SIM1 (SheetMetal1, aluminium
  3.0205 from the DIN library, solid mesh, fixed hole B, hinge on holes A,
  distributed remote load (10, 10, 10) N at (50, -50, 50) mm, H-adaptive):
  maximum nodal von Mises 20.86 MPa. It needs the benchmark part, so it runs only
  when ``SOLIDWORKS_MCP_C049_PART`` names a copy of ``SheetMetal1``; the test
  works on its own copy of that file.

Run one with::

    powershell -ExecutionPolicy Bypass -File tests\\scripts\\live_demo.ps1 `
        -Test tests/live/test_live_sw_simulation_benchmark.py::test_simulation_sim1

Collected only with ``SOLIDWORKS_MCP_RUN_REAL_INTEGRATION=1`` on Windows (see
``tests/live/conftest.py``); needs a licence that includes Simulation.
"""

from __future__ import annotations

import os
import shutil
from typing import Any

import pytest

from tests.live.evidence import evidence
from tests.live.test_live_sw_static_simulation import _ok, _part_template

_C049_MPA = 20.86  # the benchmark's answer (max nodal von Mises)


async def _tools(adapter: Any) -> dict[str, Any]:
    from fastmcp import FastMCP

    from solidworks_mcp.tools.modeling import register_modeling_tools
    from solidworks_mcp.tools.simulation import register_simulation_tools

    mcp = FastMCP("simulation-benchmark-live")
    await register_modeling_tools(mcp, adapter, {})
    await register_simulation_tools(mcp, adapter, {})
    return {t.name: t.fn for t in await mcp.list_tools()}


def _faces(listed: dict[str, Any]) -> list[dict[str, Any]]:
    return listed["faces"]


@pytest.mark.asyncio
async def test_rod_remote_load_hinge_and_solid_copy(scratch, tmp_path):
    from solidworks_mcp.adapters.base import ExtrusionParameters

    adapter = scratch.adapter
    tools = await _tools(adapter)
    assert (await adapter.create_part(template=_part_template())).is_success
    assert (await adapter.create_sketch("Right")).is_success
    assert (await adapter.add_circle(0, 0, 5)).is_success
    assert (await adapter.exit_sketch()).is_success
    assert (await adapter.create_extrusion(ExtrusionParameters(depth=100))).is_success
    assert (await adapter.set_material("Plain Carbon Steel")).is_success

    out = str(tmp_path / "rod_solid.sldprt")
    scratch.written_files += [out, str(tmp_path / "rod_solid.x_t")]
    copy = await _ok(tools["create_solid_copy"], {"output_path": out})
    assert copy["volume_mm3"]["copy"] == pytest.approx(
        copy["volume_mm3"]["original"], rel=1e-6
    )
    assert copy["material"] == "Plain Carbon Steel"

    faces = _faces(await _ok(tools["list_faces"], {}))
    ends = sorted(
        (f for f in faces if f["surface"] == "plane"),
        key=lambda f: f["box_mm"]["min"][0],
    )
    side = next(f for f in faces if f["surface"] == "cylinder")
    fixed_end, free_end = ends[0]["face_id"], ends[-1]["face_id"]

    created = await _ok(tools["create_study"], {"name": "Remote"})
    assert created["adaptive"] == {"method": "none"}
    assert created["body_treatment"] == "solid"
    await _ok(tools["set_study_material"], {"material_name": "Plain Carbon Steel"})
    await _ok(tools["add_fixture"], {"faces": [fixed_end]})
    remote = await _ok(
        tools["add_remote_load"],
        {
            "faces": [free_end],
            "force_n": [0, -100, 0],
            "location_mm": [150, 0, 0],
            "connection": "distributed",
        },
    )
    # SOLIDWORKS' own name for it: "RemoteLoads/Mass-1" on 2025 SP5.
    assert remote["name"].startswith("Remote")
    studies = (await _ok(tools["list_studies"]))["studies"]
    assert studies[0]["load_count"] == 1

    run = await _ok(tools["run_study"])
    assert run["adaptive"] == "none"
    results = await _ok(tools["get_study_results"])
    reactions = results["reaction_force_n"]
    evidence("rod reactions", {"reaction_force_n": reactions, "mesh": results["mesh"]})
    assert reactions["y"] == pytest.approx(100.0, rel=0.01)
    assert abs(reactions["x"]) < 0.5 and abs(reactions["z"]) < 0.5
    assert results["mesh"]["node_count"] > 0

    adaptive = await _ok(tools["create_study"], {"name": "Hinged", "adaptive": "h"})
    assert adaptive["adaptive"]["method"] == "h"
    assert adaptive["adaptive"]["max_loops"] is not None
    hinge = await _ok(
        tools["add_fixture"], {"faces": [side["face_id"]], "fixture_type": "hinge"}
    )
    assert hinge["fixture_type"] == "hinge"
    roller = await tools["add_fixture"](
        {"faces": [side["face_id"]], "fixture_type": "roller"}
    )
    evidence("roller on a cylinder", roller)
    assert roller["status"] == "error" and "needs plane faces" in roller["message"]
    hinged = next(
        s
        for s in (await _ok(tools["list_studies"]))["studies"]
        if s["name"] == "Hinged"
    )
    assert hinged["adaptive"] == "h" and hinged["fixture_count"] == 1


@pytest.mark.asyncio
async def test_simulation_sim1(scratch, tmp_path):
    source = os.environ.get("SOLIDWORKS_MCP_C049_PART")
    if not source or not os.path.isfile(source):
        pytest.skip(
            "set SOLIDWORKS_MCP_C049_PART to a copy of the SIM1 SheetMetal1 part"
        )
    adapter = scratch.adapter
    tools = await _tools(adapter)
    part = str(tmp_path / "SheetMetal1_c049.sldprt")
    shutil.copyfile(source, part)
    solid = str(tmp_path / "SheetMetal1_c049_solid.sldprt")
    scratch.written_files += [part, solid, str(tmp_path / "SheetMetal1_c049_solid.x_t")]
    assert (await adapter.open_model(part)).is_success

    # Sheet metal comes in as a shell; the problem wants a solid mesh.
    shell = await _ok(tools["create_study"], {"name": "Shell check"})
    evidence("sheet metal study", shell)
    assert shell["body_treatment"] == "shell"
    copy = await _ok(tools["create_solid_copy"], {})
    assert copy["path"].lower() == solid.lower()
    assert copy["volume_mm3"]["copy"] == pytest.approx(
        copy["volume_mm3"]["original"], rel=1e-6
    )

    faces = _faces(await _ok(tools["list_faces"], {}))
    holes_a = [
        f["face_id"]
        for f in faces
        if f["surface"] == "cylinder" and f.get("radius_mm") == pytest.approx(4.0)
    ]
    hole_b = [
        f["face_id"]
        for f in faces
        if f["surface"] == "cylinder"
        and f.get("radius_mm") == pytest.approx(5.0)
        and abs(f["axis"][1]) > 0.99
    ]
    top = [
        f["face_id"]
        for f in faces
        if f["surface"] == "plane"
        and f["box_mm"]["min"][1] == pytest.approx(-2.0)
        and f["box_mm"]["max"][1] == pytest.approx(-2.0)
        and f["area_mm2"] > 1000
    ]
    assert (len(holes_a), len(hole_b), len(top)) == (2, 1, 1), faces

    created = await _ok(tools["create_study"], {"name": "SIM1", "adaptive": "h"})
    assert created["body_treatment"] == "solid"
    await _ok(
        tools["set_study_material"],
        {
            "material_name": "3.0205 (EN-AW 1200)",
            "database": "SOLIDWORKS DIN Materials",
        },
    )
    await _ok(tools["add_fixture"], {"faces": hole_b})
    await _ok(tools["add_fixture"], {"faces": holes_a, "fixture_type": "hinge"})
    await _ok(
        tools["add_remote_load"],
        {
            "faces": top,
            "force_n": [10, 10, 10],
            "location_mm": [50, -50, 50],
            "connection": "distributed",
        },
    )
    await _ok(tools["mesh_study"], {})
    await _ok(tools["run_study"])
    results = await _ok(tools["get_study_results"])
    stress = results["von_mises_mpa"]["max"]["value"]
    evidence(
        "SIM1",
        {
            "von_mises_max_mpa": stress,
            "expected_mpa": _C049_MPA,
            "reaction_force_n": results["reaction_force_n"],
            "mesh": results["mesh"],
        },
    )
    assert stress == pytest.approx(_C049_MPA, rel=0.01)
    for axis in ("x", "y", "z"):
        assert results["reaction_force_n"][axis] == pytest.approx(-10.0, rel=0.01)
