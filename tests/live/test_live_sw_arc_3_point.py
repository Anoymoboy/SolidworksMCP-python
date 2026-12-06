r"""A 3-point arc (add-3-point-arc), on real SolidWorks.

On the Front Plane, `add_arc_3_point` goes through MCP as an agent would
call it: from (-20, 0) to (20, 0) through (0, 20), a half circle of radius
20 mm, 62.832 mm long (read back from the sketch). A line closes it and the
half disc is extruded 10 mm: pi * 20^2 / 2 * 10 = 6283.2 mm³. Three points
on one line are refused.

Run with::

    powershell -ExecutionPolicy Bypass -File tests\scripts\live_demo.ps1 `
        -Test tests/live/test_live_sw_arc_3_point.py::test_a_half_disc

Collected only with ``SOLIDWORKS_MCP_RUN_REAL_INTEGRATION=1`` on Windows (see
``tests/live/conftest.py``).
"""

from __future__ import annotations

import math

import pytest

from tests.live.test_live_sw_sketch_edits import _call, _tools, _volume
from tests.live.test_live_sw_static_simulation import _part_template


@pytest.mark.asyncio
async def test_a_half_disc(scratch):
    from solidworks_mcp.adapters.base import ExtrusionParameters

    adapter = scratch.adapter
    tools = await _tools(adapter)
    assert (await adapter.create_part(template=_part_template())).is_success
    assert (await adapter.create_sketch("Front")).is_success

    arc = await _call(
        tools["add_arc_3_point"],
        {"start_mm": [-20, 0], "end_mm": [20, 0], "through_mm": [0, 20]},
        "arc from (-20, 0) to (20, 0) through (0, 20)",
    )
    line = await _call(
        tools["add_arc_3_point"],
        {"start_mm": [0, 0], "end_mm": [10, 0], "through_mm": [20, 0]},
        "three points on a line",
    )

    assert arc["status"] == "success", arc
    assert arc["data"]["radius_mm"] == pytest.approx(20.0)
    assert arc["data"]["length_mm"] == pytest.approx(20 * math.pi, abs=0.01)
    assert line["status"] == "error" and line["error_type"] == "invalid_input"
    assert (await adapter.add_line(-20, 0, 20, 0)).is_success
    assert (await adapter.exit_sketch()).is_success
    made = await adapter.create_extrusion(ExtrusionParameters(depth=10))
    assert made.is_success, made.error
    await _volume(adapter, "half disc extruded 10 mm", math.pi * 400 / 2 * 10)
