"""Drawing dimensions and hole callouts (add-drawing-details, phase B), on real SolidWorks.

The 60 x 40 x 10 mm plate with a 10 mm hole through its centre (30, 20) and
its 1:1 drawing with a front view are built as in
``test_live_sw_drawing_views.py``. Dimensions go through the MCP tools with
model points in mm, and every value is read back:

- the width (60 mm), the height (40 mm) and the hole's diameter (10 mm); a
  point off the plate is refused and adds nothing;
- a hole callout on the hole ("⌀10 THRU"), auto-dimensioning the front view,
  and a dimension asked for inside a 2:1 detail view refused with a pointer
  to its parent (SOLIDWORKS lists no edges in a detail view).

Run one with::

    powershell -ExecutionPolicy Bypass -File tests\\scripts\\live_demo.ps1 `
        -Test tests/live/test_live_sw_drawing_dimensions.py::test_width_height_and_hole

Collected only with ``SOLIDWORKS_MCP_RUN_REAL_INTEGRATION=1`` on Windows (see
``tests/live/conftest.py``).
"""

from __future__ import annotations

from typing import Any

import pytest

from tests.live.test_live_sw_drawing_views import _call, _plate_drawing


async def _tools(adapter: Any) -> dict[str, Any]:
    from fastmcp import FastMCP

    from solidworks_mcp.tools.drawing import register_drawing_tools
    from solidworks_mcp.tools.drawing_analysis import register_drawing_analysis_tools

    mcp = FastMCP("drawing-dimensions-live")
    await register_drawing_tools(mcp, adapter, {})
    await register_drawing_analysis_tools(mcp, adapter, {})
    return {t.name: t.fn for t in await mcp.list_tools()}


async def _dimension(tools: dict[str, Any], args: dict[str, Any], label: str) -> float:
    result = await _call(tools["add_dimension"], args, label)
    assert result["status"] == "success", result
    return result["data"]["value"]


@pytest.mark.asyncio
async def test_width_height_and_hole(scratch, tmp_path):
    tools = await _tools(scratch.adapter)
    front = await _plate_drawing(scratch, tmp_path)

    width = await _dimension(
        tools,
        {"view": front, "kind": "horizontal", "points_mm": [[0, 20, 10], [60, 20, 10]]},
        "add_dimension width (hand: 60 mm)",
    )
    height = await _dimension(
        tools,
        {"view": front, "kind": "vertical", "points_mm": [[30, 0, 10], [30, 40, 10]]},
        "add_dimension height (hand: 40 mm)",
    )
    hole = await _dimension(
        tools,
        {"view": front, "kind": "diameter", "points_mm": [[35, 20, 10]]},
        "add_dimension hole diameter (hand: 10 mm)",
    )
    assert width == pytest.approx(60.0, abs=0.01)
    assert height == pytest.approx(40.0, abs=0.01)
    assert hole == pytest.approx(10.0, abs=0.01)

    off = await _call(
        tools["add_dimension"],
        {"view": front, "kind": "diameter", "points_mm": [[-5, 20, 10]]},
        "add_dimension on a point off the plate",
    )
    assert off["status"] == "error" and off["error_type"] == "invalid_input", off
    listed = await _call(
        tools["analyze_drawing_dimensions"], {}, "analyze_drawing_dimensions"
    )
    assert listed["data"]["count"] == 3


@pytest.mark.asyncio
async def test_callout_auto_and_a_detail(scratch, tmp_path):
    tools = await _tools(scratch.adapter)
    front = await _plate_drawing(scratch, tmp_path)

    callout = await _call(
        tools["add_hole_callout"],
        {"view": front, "point_mm": [35, 20, 10]},
        "add_hole_callout on the hole",
    )
    assert callout["status"] == "success", callout
    assert "10" in callout["data"]["text"] and "THRU" in callout["data"]["text"]

    auto = await _call(
        tools["auto_dimension_view"], {"view": front}, "auto_dimension_view front"
    )
    assert auto["status"] == "success", auto
    assert auto["data"]["count"] >= 1
    assert all(d["value"] > 0 for d in auto["data"]["added"])

    detail = await _call(
        tools["create_detail_view"],
        {"view": front, "center_mm": [30, 20, 10], "radius_mm": 8, "scale": "2:1"},
        "create_detail_view around the hole",
    )
    assert detail["status"] == "success", detail
    refused = await _call(
        tools["add_dimension"],
        {
            "view": detail["data"]["name"],
            "kind": "diameter",
            "points_mm": [[35, 20, 10]],
        },
        "add_dimension inside the detail view",
    )
    assert refused["status"] == "error" and refused["error_type"] == "invalid_input"
    assert front in refused["message"]
    listed = await _call(
        tools["analyze_drawing_dimensions"], {}, "analyze_drawing_dimensions"
    )
    assert listed["data"]["per_view"][detail["data"]["name"]] == 0
    assert listed["data"]["per_view"][front] == auto["data"]["dimensions_in_view"] + 1
