r"""A bounding box reference feature (add-bounding-box), on real SolidWorks.

A 40 x 10 mm rectangle turned 30 degrees on Front Plane, extruded 5 mm. The
tool goes through MCP as an agent would call it:

- the best fit reads 40 x 10 x 5 mm, 2000 mm3;
- after deleting it, a box square to Top Plane reads
  40 cos 30 + 10 sin 30 = 39.64 by 40 sin 30 + 10 cos 30 = 28.66 by 5 mm,
  5680.61 mm3;
- a second box and an unknown plane are refused.

Run with::

    powershell -ExecutionPolicy Bypass -File tests\scripts\live_demo.ps1 `
        -Test tests/live/test_live_sw_bounding_box.py::test_best_fit_and_square_to_top

Collected only with ``SOLIDWORKS_MCP_RUN_REAL_INTEGRATION=1`` on Windows (see
``tests/live/conftest.py``).
"""

from __future__ import annotations

import math
from typing import Any

import pytest

from tests.live.test_live_sw_static_simulation import _part_template
from tests.live.test_live_sw_surface_finish import _call


async def _tools(adapter: Any) -> dict[str, Any]:
    from fastmcp import FastMCP

    from solidworks_mcp.tools.modeling import register_modeling_tools

    mcp = FastMCP("bounding-box-live")
    await register_modeling_tools(mcp, adapter, {})
    return {t.name: t.fn for t in await mcp.list_tools()}


@pytest.mark.asyncio
async def test_best_fit_and_square_to_top(scratch):
    from solidworks_mcp.adapters.base import ExtrusionParameters

    adapter = scratch.adapter
    tools = await _tools(adapter)
    assert (await adapter.create_part(template=_part_template())).is_success
    assert (await adapter.create_sketch("Front")).is_success
    c, s = math.cos(math.radians(30)), math.sin(math.radians(30))
    corners = [
        (0, 0),
        (40 * c, 40 * s),
        (40 * c - 10 * s, 40 * s + 10 * c),
        (-10 * s, 10 * c),
    ]
    for (x1, y1), (x2, y2) in zip(corners, corners[1:] + corners[:1], strict=True):
        assert (await adapter.add_line(x1, y1, x2, y2)).is_success
    assert (await adapter.exit_sketch()).is_success
    assert (await adapter.create_extrusion(ExtrusionParameters(depth=5))).is_success
    tool = tools["add_bounding_box"]

    best = await _call(tool, None, "best fit")
    second = await _call(tool, {"plane": "Top"}, "a second box")
    assert (await adapter.delete_feature("Bounding Box")).is_success
    unknown = await _call(tool, {"plane": "Plane9"}, "unknown plane")
    top = await _call(tool, {"plane": "Top"}, "square to Top Plane")

    assert best["data"]["length_mm"] == pytest.approx(40.0, abs=0.01)
    assert best["data"]["width_mm"] == pytest.approx(10.0, abs=0.01)
    assert best["data"]["thickness_mm"] == pytest.approx(5.0, abs=0.01)
    assert best["data"]["volume_mm3"] == pytest.approx(2000.0, abs=0.5)
    assert second["status"] == "error" and second["error_type"] == "invalid_input"
    assert unknown["status"] == "error" and unknown["error_type"] == "not_found"
    assert top["data"]["fit"] == "Top Plane"
    assert top["data"]["length_mm"] == pytest.approx(40 * c + 10 * s, abs=0.01)
    assert top["data"]["width_mm"] == pytest.approx(40 * s + 10 * c, abs=0.01)
    assert top["data"]["thickness_mm"] == pytest.approx(5.0, abs=0.01)
    assert top["data"]["volume_mm3"] == pytest.approx(
        (40 * c + 10 * s) * (40 * s + 10 * c) * 5, abs=1.0
    )
