"""The static simulation tools (add-static-simulation), checked on real SolidWorks.

A 10 x 10 x 100 mm Plain Carbon Steel bar along +X (sketched on the Right
Plane), fixed at x = 0, through the MCP tools as an agent would call them:

- a 1000 N normal force on the free end: maximum displacement within 2 % of
  F L / (E A), and the end moves -X (the force pushes into the face);
- the same load as a 10 MPa pressure: the same displacement;
- 100 N along Top Plane's normal, reversed: a cantilever, tip deflection
  within 5 % of F L^3 / (3 E I), downwards;
- the error paths (no fixture, unknown study, a point off the part) and
  `list_studies` after each step.

Run one with::

    powershell -ExecutionPolicy Bypass -File tests\\scripts\\live_demo.ps1 `
        -Test tests/live/test_live_sw_static_simulation.py::test_axial_bar_force_pressure_and_errors

Collected only with ``SOLIDWORKS_MCP_RUN_REAL_INTEGRATION=1`` on Windows (see
``tests/live/conftest.py``). Developed on SOLIDWORKS 2025 (33.5.0) Student
Edition; needs a licence that includes Simulation.
"""

from __future__ import annotations

import glob
import os
from typing import Any

import pytest

from tests.live.evidence import evidence

_SIDE, _LENGTH = 10.0, 100.0  # mm
_E = 210000.0  # MPa, Plain Carbon Steel in the SOLIDWORKS library
_AXIAL_MM = 1000.0 * _LENGTH / (_E * _SIDE**2)  # 0.0047619
_CANTILEVER_MM = 100.0 * _LENGTH**3 / (3 * _E * _SIDE**4 / 12)  # 0.19048


def _part_template() -> str | None:
    """An explicit part template, for installs whose default is unset."""
    explicit = os.environ.get("SOLIDWORKS_MCP_PART_TEMPLATE")
    if explicit:
        return explicit
    found = sorted(
        glob.glob(r"C:\ProgramData\SOLIDWORKS\SOLIDWORKS 20*\templates\Part.PRTDOT")
    )
    return found[-1] if found else None


async def _tools(adapter: Any) -> dict[str, Any]:
    from fastmcp import FastMCP

    from solidworks_mcp.tools.modeling import register_modeling_tools
    from solidworks_mcp.tools.simulation import register_simulation_tools

    mcp = FastMCP("static-simulation-live")
    await register_modeling_tools(mcp, adapter, {})
    await register_simulation_tools(mcp, adapter, {})
    return {t.name: t.fn for t in await mcp.list_tools()}


async def _bar(adapter: Any, tools: dict[str, Any]) -> tuple[str, str]:
    """Build the bar; return the face ids of its x = 0 and x = 100 ends."""
    from solidworks_mcp.adapters.base import ExtrusionParameters

    assert (await adapter.create_part(template=_part_template())).is_success
    assert (await adapter.create_sketch("Right")).is_success
    h = _SIDE / 2
    assert (await adapter.add_rectangle(-h, -h, h, h)).is_success
    assert (await adapter.exit_sketch()).is_success
    extrude = ExtrusionParameters(depth=_LENGTH)
    assert (await adapter.create_extrusion(extrude)).is_success
    faces = (await tools["list_faces"]({"surface_type": ["plane"]}))["data"]["faces"]
    ends = [f for f in faces if abs(f["normal"][0]) == 1.0]
    ends.sort(key=lambda f: f["box_mm"]["min"][0])
    assert len(ends) == 2, faces
    near, far = ends
    assert far["box_mm"]["min"][0] - near["box_mm"]["min"][0] == pytest.approx(_LENGTH)
    return near["face_id"], far["face_id"]


async def _ok(call: Any, args: dict[str, Any] | None = None, label: str = "") -> dict:
    result = await (call(args) if args is not None else call())
    evidence(label or call.__name__, result)
    assert result["status"] == "success", result
    return result["data"]


@pytest.mark.asyncio
async def test_axial_bar_force_pressure_and_errors(scratch, tmp_path):
    adapter = scratch.adapter
    tools = await _tools(adapter)
    fixed_end, free_end = await _bar(adapter, tools)
    # Two studies of an unsaved part can stop SOLIDWORKS (COM pitfall #111).
    path = str(tmp_path / "axial_bar.sldprt")
    scratch.written_files.append(path)
    assert (await adapter.save_file(path)).is_success

    await _ok(tools["create_study"], {"name": "Axial"})
    material = await _ok(
        tools["set_study_material"], {"material_name": "Plain Carbon Steel"}
    )
    assert material["elastic_modulus_mpa"] == pytest.approx(_E)

    # error: no fixture or load yet
    early = await tools["run_study"]()
    evidence("run_study without a fixture", early)
    assert early["status"] == "error" and "a fixture" in early["message"]

    fixture = await _ok(tools["add_fixture"], {"faces": [fixed_end]})
    assert fixture["faces"][0]["area_mm2"] == pytest.approx(_SIDE**2)
    # error: a point off the part adds nothing
    off = await tools["add_load"](
        {"faces": [[500.0, 500.0, 500.0]], "load_type": "force", "value": 1}
    )
    assert (
        off["status"] == "error" and "not a face of the active part" in off["message"]
    )
    await _ok(
        tools["add_load"], {"faces": [free_end], "load_type": "force", "value": 1000}
    )

    studies = (await _ok(tools["list_studies"]))["studies"]
    axial = next(s for s in studies if s["name"] == "Axial")
    assert (axial["fixture_count"], axial["load_count"]) == (1, 1)
    assert axial["material"] == "Plain Carbon Steel" and not axial["has_results"]

    run = await _ok(tools["run_study"])
    assert run["meshed_with_defaults"] is True
    results = await _ok(tools["get_study_results"])
    stretch = results["displacement_mm"]["max_resultant"]["value"]
    evidence("axial", {"fea_mm": stretch, "hand_mm": _AXIAL_MM})
    assert stretch == pytest.approx(_AXIAL_MM, rel=0.02)
    assert results["displacement_mm"]["ux"]["min"]["value"] == pytest.approx(
        -_AXIAL_MM, rel=0.02
    )  # pushed into the free end: it moves -X
    assert results["factor_of_safety"]["min"] > 1

    # the same load as a pressure
    await _ok(tools["create_study"], {"name": "Pressure"})
    await _ok(tools["add_fixture"], {"faces": [fixed_end]})
    await _ok(
        tools["add_load"], {"faces": [free_end], "load_type": "pressure", "value": 10}
    )
    await _ok(tools["run_study"], {"study": "Pressure"})
    pressed = await _ok(tools["get_study_results"], {"study": "Pressure"})
    assert pressed["displacement_mm"]["max_resultant"]["value"] == pytest.approx(
        stretch, rel=0.01
    )

    unknown = await tools["get_study_results"]({"study": "Nope"})
    assert unknown["status"] == "error" and "Axial" in unknown["message"]


@pytest.mark.asyncio
async def test_cantilever_with_a_plane_direction_force(scratch):
    adapter = scratch.adapter
    tools = await _tools(adapter)
    fixed_end, free_end = await _bar(adapter, tools)

    await _ok(tools["create_study"], {"name": "Cantilever"})
    await _ok(tools["set_study_material"], {"material_name": "Plain Carbon Steel"})
    await _ok(tools["add_fixture"], {"faces": [fixed_end]})
    load = await _ok(
        tools["add_load"],
        {
            "faces": [free_end],
            "load_type": "force",
            "value": 100,
            "direction": "Top Plane",
            "reverse": True,
        },
    )
    assert load["direction"] == "Top Plane" and load["reverse"] is True
    mesh = await _ok(tools["mesh_study"], {"element_size_mm": 2.0})
    assert mesh["element_size_mm"] == 2.0 and mesh["node_count"] > 1000

    run = await _ok(tools["run_study"])
    assert run["meshed_with_defaults"] is False
    results = await _ok(tools["get_study_results"])
    tip = results["displacement_mm"]["uy"]["min"]["value"]
    evidence("cantilever", {"fea_mm": tip, "hand_mm": -_CANTILEVER_MM})
    assert tip == pytest.approx(-_CANTILEVER_MM, rel=0.05)  # reversed: -Y


@pytest.mark.asyncio
async def test_a_study_that_is_not_active_is_meshed_and_solved(scratch, tmp_path):
    """Mesh and run a study by name while another is active.

    The lookup left A's study object stale (B was fetched after it): meshing
    A did nothing, running it failed with MeshNotFound (23) and its results
    could not be read (a robot-arm build). A 1000 N study and a 2000 N one:
    each solves to its own stretch. The part is saved first: two studies
    solved on an unsaved part stopped on a sharing-violation box.
    """
    adapter = scratch.adapter
    tools = await _tools(adapter)
    fixed_end, free_end = await _bar(adapter, tools)
    path = str(tmp_path / "two_studies_bar.SLDPRT")
    assert (await adapter.save_file(path)).is_success
    scratch.written_files.append(path)
    for name, force in (("A", 1000), ("B", 2000)):
        await _ok(tools["create_study"], {"name": name})
        await _ok(
            tools["set_study_material"],
            {"material_name": "Plain Carbon Steel", "study": name},
        )
        await _ok(tools["add_fixture"], {"faces": [fixed_end], "study": name})
        await _ok(
            tools["add_load"],
            {"faces": [free_end], "load_type": "force", "value": force, "study": name},
        )
    studies = (await _ok(tools["list_studies"]))["studies"]
    assert [s["name"] for s in studies if s.get("active")] == ["B"]

    await _ok(tools["mesh_study"], {"study": "A"}, "mesh A while B is active")
    await _ok(tools["run_study"], {"study": "A"}, "run A")
    a = await _ok(tools["get_study_results"], {"study": "A"}, "results of A")
    await _ok(tools["run_study"], {"study": "B"}, "run B")
    b = await _ok(tools["get_study_results"], {"study": "B"}, "results of B")

    stretch = [
        a["displacement_mm"]["max_resultant"]["value"],
        b["displacement_mm"]["max_resultant"]["value"],
    ]
    evidence("stretch of A and B (hand: 0.00476, 0.00952 mm)", stretch)
    assert stretch[0] == pytest.approx(_AXIAL_MM, rel=0.02)
    assert stretch[1] == pytest.approx(2 * _AXIAL_MM, rel=0.02)
