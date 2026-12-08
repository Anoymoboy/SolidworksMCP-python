r"""Casting rays at a part (add-cast-rays), on real SolidWorks.

A 40 x 30 x 20 mm block (x 0..40, y 0..30, z 0..20) with a 10 mm hole along
z at (20, 15). Through MCP as an agent would call it, cast_rays sends:

- one ray down at (5, 15): enters the top (z 20, normal +z, 1121.46 mm2 with
  the hole) at 80 mm and leaves the bottom at 100 mm: 20 mm of material;
- one ray along x at y 15, z 10: enters at x 0, leaves into the hole at
  x 15 (the hole wall: one 628.32 mm2 face, its normal +x, into the hole),
  enters again at x 25 (normal -x) and leaves at x 40: 30 mm of material;
- one ray down the hole's axis: no hits;
- one ray from inside, along +y: starts inside, leaves at y 30 after 5 mm.

Run with::

    powershell -ExecutionPolicy Bypass -File tests\scripts\live_demo.ps1 `
        -Test tests/live/test_live_sw_cast_rays.py::test_rays_through_a_holed_block

Collected only with ``SOLIDWORKS_MCP_RUN_REAL_INTEGRATION=1`` on Windows (see
``tests/live/conftest.py``).
"""

from __future__ import annotations

import math

import pytest

from tests.live.test_live_sw_remove_material import _tools
from tests.live.test_live_sw_static_simulation import _part_template
from tests.live.test_live_sw_surface_finish import _call


@pytest.mark.asyncio
async def test_rays_through_a_holed_block(scratch):
    from solidworks_mcp.adapters.base import ExtrusionParameters

    adapter = scratch.adapter
    tools = await _tools(adapter)
    assert (await adapter.create_part(template=_part_template())).is_success
    assert (await adapter.create_sketch("Front")).is_success
    assert (await adapter.add_rectangle(0, 0, 40, 30)).is_success
    assert (await adapter.add_circle(20, 15, 5)).is_success
    assert (await adapter.exit_sketch()).is_success
    assert (await adapter.create_extrusion(ExtrusionParameters(depth=20))).is_success

    cast = await _call(
        tools["cast_rays"],
        {
            "rays": [
                {"origin_mm": [5, 15, 100], "direction": [0, 0, -1]},
                {"origin_mm": [-10, 15, 10], "direction": [2, 0, 0]},
                {"origin_mm": [20, 15, 100], "direction": [0, 0, -1]},
                {"origin_mm": [5, 25, 10], "direction": [0, 1, 0]},
            ]
        },
        "cast",
    )
    wrong = await _call(
        tools["cast_rays"],
        {"rays": [{"origin_mm": [0, 0, 0], "direction": [0, 0, 0]}]},
        "zero direction",
    )

    assert cast["status"] == "success", cast
    down, across, hole, inside = cast["data"]["rays"]
    assert [(h["entering"], h["distance_mm"]) for h in down["hits"]] == [
        (True, pytest.approx(80.0, abs=1e-6)),
        (False, pytest.approx(100.0, abs=1e-6)),
    ]
    assert down["hits"][0]["normal"] == pytest.approx([0, 0, 1], abs=1e-6)
    assert down["hits"][1]["normal"] == pytest.approx([0, 0, -1], abs=1e-6)
    assert down["hits"][0]["face_area_mm2"] == pytest.approx(
        1200 - math.pi * 25, abs=1e-3
    )
    assert down["material_mm"] == pytest.approx(20.0, abs=1e-6)
    assert [h["point_mm"][0] for h in across["hits"]] == pytest.approx(
        [0, 15, 25, 40], abs=1e-6
    )
    assert [h["entering"] for h in across["hits"]] == [True, False, True, False]
    wall = [h["face_area_mm2"] for h in across["hits"][1:3]]
    assert wall == pytest.approx([math.pi * 10 * 20] * 2, abs=1e-3)
    assert across["hits"][1]["normal"] == pytest.approx([1, 0, 0], abs=1e-6)
    assert across["material_mm"] == pytest.approx(30.0, abs=1e-6)
    assert hole["hits"] == [] and hole["material_mm"] == 0.0
    assert inside["starts_inside"] is True
    assert inside["material_mm"] == pytest.approx(5.0, abs=1e-6)
    assert wrong["error_type"] == "invalid_input"
