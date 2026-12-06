r"""Surface finish symbols (add-surface-finish), on real SolidWorks.

A 60 x 40 x 10 mm plate is built and saved with the adapter's own tools; a
1:1 drawing gets a front view. `add_surface_finish` goes through MCP as an
agent would call it:

- the plate's top edge (model point 30, 40, 10) gets a machining-required
  symbol, Ra 3.2 to 1.6, "Milled": the reply reads those back, attached to
  the edge, and the view has one symbol; `analyze_drawing_annotations` lists
  it as a surface finish;
- a second symbol (Ra 6.3, machining prohibited) on the left edge makes two;
  a point on no edge is refused.

Run with::

    powershell -ExecutionPolicy Bypass -File tests\scripts\live_demo.ps1 `
        -Test tests/live/test_live_sw_surface_finish.py::test_symbols_on_the_plate

Collected only with ``SOLIDWORKS_MCP_RUN_REAL_INTEGRATION=1`` on Windows (see
``tests/live/conftest.py``).
"""

from __future__ import annotations

from typing import Any

import pytest

from tests.live.evidence import evidence
from tests.live.test_live_sw_static_simulation import _part_template


async def _tools(adapter: Any) -> dict[str, Any]:
    from fastmcp import FastMCP

    from solidworks_mcp.tools.drawing import register_drawing_tools
    from solidworks_mcp.tools.drawing_analysis import register_drawing_analysis_tools

    mcp = FastMCP("surface-finish-live")
    await register_drawing_tools(mcp, adapter, {})
    await register_drawing_analysis_tools(mcp, adapter, {})
    return {t.name: t.fn for t in await mcp.list_tools()}


async def _call(tool: Any, args: dict[str, Any] | None, label: str) -> dict[str, Any]:
    result = await (tool() if args is None else tool(args))
    evidence(label, result)
    return result


@pytest.mark.asyncio
async def test_symbols_on_the_plate(scratch, tmp_path):
    from solidworks_mcp.adapters.base import ExtrusionParameters

    adapter = scratch.adapter
    tools = await _tools(adapter)
    assert (await adapter.create_part(template=_part_template())).is_success
    assert (await adapter.create_sketch("Front")).is_success
    assert (await adapter.add_rectangle(0, 0, 60, 40)).is_success
    assert (await adapter.exit_sketch()).is_success
    assert (await adapter.create_extrusion(ExtrusionParameters(depth=10))).is_success
    path = str(tmp_path / "finish_plate.SLDPRT")
    assert (await adapter.save_file(path)).is_success
    scratch.written_files.append(path)
    assert (await adapter.create_drawing()).is_success
    placed = await adapter.create_drawing_view(
        {
            "model_path": path,
            "orientation": "front",
            "position_x": 120,
            "position_y": 150,
        }
    )
    assert placed.is_success, placed.error
    assert (await adapter.set_sheet_scale(1, 1)).is_success
    view = str(placed.data["name"])

    milled = await _call(
        tools["add_surface_finish"],
        {
            "view": view,
            "edge_point_mm": [30, 40, 10],
            "roughness": 3.2,
            "roughness_min": 1.6,
            "method": "Milled",
        },
        "add_surface_finish Ra 3.2-1.6 milled on the top edge",
    )
    assert milled["status"] == "success", milled
    data = milled["data"]
    assert (data["machining"], data["roughness"], data["roughness_min"]) == (
        "required",
        "3.2",
        "1.6",
    )
    assert data["method"] == "Milled" and data["attached"] is True
    assert data["surface_finish_count"] == 1

    rough = await _call(
        tools["add_surface_finish"],
        {
            "view": view,
            "edge_point_mm": [0, 20, 10],
            "roughness": 6.3,
            "machining": "prohibited",
        },
        "add_surface_finish Ra 6.3 prohibited on the left edge",
    )
    off = await _call(
        tools["add_surface_finish"],
        {"view": view, "edge_point_mm": [30, 20, 10], "roughness": 3.2},
        "add_surface_finish at a point on no edge",
    )
    listed = await _call(
        tools["analyze_drawing_annotations"], {}, "analyze_drawing_annotations"
    )

    assert rough["status"] == "success", rough
    assert rough["data"]["machining"] == "prohibited"
    assert rough["data"]["surface_finish_count"] == 2
    assert off["status"] == "error" and off["error_type"] == "invalid_input"
    assert listed["data"]["by_type"].get("surface_finish") == 2
