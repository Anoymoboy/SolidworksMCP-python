r"""Draft and wall-thickness analysis (add-analyze-geometry), on real SolidWorks.

A 40 x 30 mm rectangle on the Top plane extruded 20 mm (x 0..40, y 0..20,
z -30..0) with a 10 mm hole through it, the four outer walls then drafted
5 degrees about the bottom face. Through MCP as an agent would call it:

- draft against +Y: the top face is positive (90), the bottom negative
  (-90), the four drafted walls negative at -5 (they widen upward), and the
  undrafted hole requires draft (0);
- thickness: the top and bottom faces each read 20 mm, the hole wall reads
  the material out to a drafted wall (measured from a point moved onto the
  hole, not its tessellation chord), and with a 25 mm limit those are thin;
- a draft without pull_direction is invalid_input.

Run with::

    powershell -ExecutionPolicy Bypass -File tests\scripts\live_demo.ps1 `
        -Test tests/live/test_live_sw_analyze_geometry.py::test_draft_and_thickness_of_a_drafted_block

Collected only with ``SOLIDWORKS_MCP_RUN_REAL_INTEGRATION=1`` on Windows (see
``tests/live/conftest.py``).
"""

from __future__ import annotations

from typing import Any

import pytest

from tests.live.evidence import evidence
from tests.live.test_live_sw_static_simulation import _part_template
from tests.live.test_live_sw_surface_finish import _call


async def _tools(adapter: Any) -> dict[str, Any]:
    from fastmcp import FastMCP

    from solidworks_mcp.tools.analysis import register_analysis_tools

    mcp = FastMCP("analyze-geometry-live")
    await register_analysis_tools(mcp, adapter, {})
    return {t.name: t.fn for t in await mcp.list_tools()}


_WALLS = [[0, 10, -15], [40, 10, -15], [20, 10, 0], [20, 10, -30]]


@pytest.mark.asyncio
async def test_draft_and_thickness_of_a_drafted_block(scratch):
    from solidworks_mcp.adapters.base import ExtrusionParameters

    adapter = scratch.adapter
    tools = await _tools(adapter)
    assert (await adapter.create_part(template=_part_template())).is_success
    assert (await adapter.create_sketch("Top")).is_success
    assert (await adapter.add_rectangle(0, 0, 40, 30)).is_success
    assert (await adapter.add_circle(20, 15, 5)).is_success
    assert (await adapter.exit_sketch()).is_success
    assert (await adapter.create_extrusion(ExtrusionParameters(depth=20))).is_success
    drafted = await adapter.add_draft(_WALLS, [5, 0, -5], 5.0)
    assert drafted.is_success, drafted.error

    draft = await _call(
        tools["analyze_geometry"],
        {"analysis_type": "draft", "pull_direction": [0, 1, 0], "min_draft_deg": 1},
        "draft",
    )
    thick = await _call(
        tools["analyze_geometry"],
        {"analysis_type": "thickness", "min_thickness_mm": 25},
        "thickness",
    )
    wrong = await _call(
        tools["analyze_geometry"], {"analysis_type": "draft"}, "draft without pull"
    )

    assert draft["status"] == "success", draft
    data = draft["data"]
    evidence("draft counts", data["counts"])
    assert data["counts"] == {
        "positive": 1,
        "negative": 5,
        "straddle": 0,
        "requires_draft": 1,
    }
    by_class = {}
    for face in data["faces"]:
        by_class.setdefault(face["class"], []).append(face)
    assert by_class["positive"][0]["draft_min_deg"] == pytest.approx(90.0, abs=0.01)
    walls = [f for f in by_class["negative"] if f["draft_max_deg"] > -80]
    assert len(walls) == 4
    assert all(f["draft_min_deg"] == pytest.approx(-5.0, abs=0.01) for f in walls)
    (hole,) = by_class["requires_draft"]
    assert hole["surface"] == "cylinder"
    assert hole["draft_min_deg"] == pytest.approx(0.0, abs=0.01)
    assert data["faces_requiring_draft"] == [hole["index"]]

    assert thick["status"] == "success", thick
    rows = thick["data"]["faces"]
    flat = [r for r in rows if r["surface"] == "plane" and r["area_mm2"] > 1000]
    evidence(
        "thickness",
        {
            "faces": [(r["surface"], r["area_mm2"], r["thickness_mm"]) for r in rows],
            "thin_faces": thick["data"]["thin_faces"],
        },
    )
    assert thick["data"]["unmeasured"] == []
    (bore,) = [r for r in rows if r["surface"] == "cylinder"]
    assert 9.0 < bore["thickness_mm"] < 25.0  # hole wall out to a drafted wall
    assert sorted(r["thickness_mm"] for r in flat) == pytest.approx(
        [20.0, 20.0], abs=1e-3
    )
    assert {r["index"] for r in flat} <= set(thick["data"]["thin_faces"])

    assert wrong["error_type"] == "invalid_input", wrong
