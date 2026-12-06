r"""Intersection curves (add-intersection-curve), on real SolidWorks.

A 60 x 40 x 10 mm plate centred on the origin (x -30..30, y -20..20, z
0..10). A sketch on the Right Plane (x = 0) is opened and
`sketch_intersection_curve` goes through MCP as an agent would call it:

- the top, bottom and two long side faces: four lines, 40, 40, 10 and
  10 mm (the plane's cut through the plate);
- a face the plane does not cut (the end face at x = 30) adds nothing and
  is refused.

Run with::

    powershell -ExecutionPolicy Bypass -File tests\scripts\live_demo.ps1 `
        -Test tests/live/test_live_sw_intersection_curve.py::test_the_plate_cut_by_the_right_plane

Collected only with ``SOLIDWORKS_MCP_RUN_REAL_INTEGRATION=1`` on Windows (see
``tests/live/conftest.py``).
"""

from __future__ import annotations

import pytest

from tests.live.test_live_sw_sketch_edits import _call, _tools
from tests.live.test_live_sw_static_simulation import _part_template


@pytest.mark.asyncio
async def test_the_plate_cut_by_the_right_plane(scratch):
    from solidworks_mcp.adapters.base import ExtrusionParameters

    adapter = scratch.adapter
    tools = await _tools(adapter)
    assert (await adapter.create_part(template=_part_template())).is_success
    assert (await adapter.create_sketch("Front")).is_success
    assert (await adapter.add_rectangle(-30, -20, 30, 20)).is_success
    assert (await adapter.exit_sketch()).is_success
    assert (await adapter.create_extrusion(ExtrusionParameters(depth=10))).is_success
    assert (await adapter.create_sketch("Right")).is_success

    made = await _call(
        tools["sketch_intersection_curve"],
        {"face_points_mm": [[0, 0, 10], [0, 0, 0], [0, 20, 5], [0, -20, 5]]},
        "intersection with four faces",
    )
    missed = await _call(
        tools["sketch_intersection_curve"],
        {"face_points_mm": [[30, 0, 5]]},
        "a face the plane does not cut",
    )

    assert made["status"] == "success", made
    lengths = sorted(s["length_mm"] for s in made["data"]["segments"])
    assert lengths == pytest.approx([10.0, 10.0, 40.0, 40.0])
    assert len(made["data"]["added"]) == 4
    assert missed["status"] == "error" and missed["error_type"] == "invalid_input"
