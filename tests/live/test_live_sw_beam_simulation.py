"""Beam studies on real SolidWorks (add-beam-simulation, phase A).

``test_a_frame_reads_back_as_beams_with_a_solid_plate`` builds a three-member
pipe frame (1000 mm along X, 800 mm up Y from its end, 600 mm along Z from
the origin) with the weldment tools, plus a 100 x 100 x 10 mm plate under the
origin as its own body, then through the simulation tools:

- ``set_study_beams`` with no arguments reads three beams and one solid
  plate, converts nothing and recalculates the joints;
- the Y member, named by a point on it, becomes a truss with section values
  that read back;
- the plate, named by its body name, becomes a beam and goes back to solid;
- an unknown body is refused with ``invalid_input``, changing nothing.

Run it with::

    powershell -ExecutionPolicy Bypass -File tests\\scripts\\live_demo.ps1 `
        -Test tests/live/test_live_sw_beam_simulation.py

Collected only with ``SOLIDWORKS_MCP_RUN_REAL_INTEGRATION=1`` on Windows (see
``tests/live/conftest.py``); needs a licence that includes Simulation.
"""

from __future__ import annotations

from typing import Any

import pytest

from tests.live.evidence import evidence
from tests.live.test_live_sw_static_simulation import _ok, _part_template

_PIPE = {"standard": "ansi inch", "profile_type": "pipe", "size": "1.5 sch 40"}
_OD_RADIUS_MM = 24.13


async def _tools(adapter: Any) -> dict[str, Any]:
    from fastmcp import FastMCP

    from solidworks_mcp.tools.simulation import register_simulation_tools
    from solidworks_mcp.tools.weldments import register_weldment_tools

    mcp = FastMCP("beam-simulation-live")
    await register_weldment_tools(mcp, adapter, {})
    await register_simulation_tools(mcp, adapter, {})
    return {t.name: t.fn for t in await mcp.list_tools()}


def _elements(data: dict[str, Any]) -> dict[str, str]:
    return {row["name"]: row["element"] for row in data["bodies"]}


@pytest.mark.asyncio
async def test_a_frame_reads_back_as_beams_with_a_solid_plate(scratch):
    from solidworks_mcp.adapters.base import ExtrusionParameters

    adapter = scratch.adapter
    tools = await _tools(adapter)
    assert (await adapter.create_part(template=_part_template())).is_success
    await _ok(tools["create_3d_sketch"], {})
    segments = []
    for start, end in (
        ([0, 0, 0], [1000, 0, 0]),
        ([1000, 0, 0], [1000, 800, 0]),
        ([0, 0, 0], [0, 0, 600]),
    ):
        line = await _ok(tools["add_3d_line"], {"start_mm": start, "end_mm": end})
        segments.append(line["segment_name"])
    assert (await adapter.exit_sketch()).is_success
    await _ok(
        tools["add_structural_member"],
        {
            "sketch_name": "3DSketch1",
            **_PIPE,
            "groups": [{"segments": [s]} for s in segments],
        },
    )
    assert (await adapter.create_sketch("Top Plane")).is_success
    assert (await adapter.add_rectangle(-50, -50, 50, 50)).is_success
    assert (await adapter.exit_sketch()).is_success
    plate = await adapter.create_extrusion(
        ExtrusionParameters(depth=10, reverse_direction=True, merge_result=False)
    )
    assert plate.is_success, plate.error
    assert (await adapter.set_material("Plain Carbon Steel")).is_success
    await _ok(tools["create_study"], {"name": "Frame"})

    held = await _ok(tools["set_study_beams"], {}, "set_study_beams (all)")
    elements = _elements(held)
    assert sorted(elements.values()) == ["beam", "beam", "beam", "solid"]
    plate_name = next(n for n, e in elements.items() if e == "solid")
    assert held["changed"] == []
    assert held["body_treatment"] == "mixed" and held["beam_count"] == 3
    assert held["joints_recalculated"] is True
    beam = next(row for row in held["bodies"] if row["element"] == "beam")
    # SOLIDWORKS' J for the pipe: 2I of the section (pi/32 (D^4 - d^4)).
    assert beam["torsional_constant_mm4"] == pytest.approx(257975.6, rel=1e-3)
    assert beam["shear_factor_y"] > 0 and beam["shear_factor_z"] > 0

    truss = await _ok(
        tools["set_study_beams"],
        {
            "bodies": [[1000 + _OD_RADIUS_MM, 400, 0]],
            "element": "truss",
            "torsional_constant_mm4": 27800,
            "shear_factor_y": 1,
            "shear_factor_z": 1,
        },
        "set_study_beams (Y member a truss)",
    )
    changed = truss["changed"]
    assert len(changed) == 1
    row = next(r for r in truss["bodies"] if r["name"] == changed[0])
    assert row["element"] == "truss"
    assert row["torsional_constant_mm4"] == pytest.approx(27800, rel=1e-6)
    assert (row["shear_factor_y"], row["shear_factor_z"]) == (1.0, 1.0)
    assert sorted(_elements(truss).values()) == ["beam", "beam", "solid", "truss"]

    as_beam = await _ok(
        tools["set_study_beams"], {"bodies": [plate_name]}, "plate as a beam"
    )
    assert _elements(as_beam)[plate_name] == "beam"
    assert as_beam["body_treatment"] == "beam"
    back = await _ok(
        tools["set_study_beams"],
        {"bodies": [plate_name], "element": "solid"},
        "plate back to solid",
    )
    assert _elements(back)[plate_name] == "solid"
    assert back["changed"] == [plate_name]

    refused = await tools["set_study_beams"]({"bodies": ["no such body"]})
    evidence("set_study_beams (unknown body)", refused)
    assert refused["status"] == "error"
    assert refused["error_type"] == "invalid_input"
    after = await _ok(
        tools["set_study_beams"], {"bodies": [changed[0]], "element": "truss"}
    )
    assert after["changed"] == []  # the refusal changed nothing
