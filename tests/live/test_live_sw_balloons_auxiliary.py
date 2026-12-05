r"""Auxiliary views and balloons (add-balloons-auxiliary-views), on real SolidWorks.

Parts and the assembly are built with the adapter's own tools and saved; the
tools are then called as an agent would call them and read back:

- an auxiliary view of a 10 mm plate whose top-right corner is cut at 45
  degrees (outline (0,0) (60,0) (60,20) (40,40) (0,40)), from the edge
  (60,20)-(40,40): type ``auxiliary``, parent the front view, 1:1, and the
  plate seen square to that edge, 70.71 x 10 mm (its outline across the
  edge direction is 50 * sqrt(2)), turned 45 degrees so its outline is
  57.07 mm square; it sits on the edge's normal. A point on no edge is
  refused;
- balloons on an isometric view of a two-part assembly: items 1 and 2; a
  second call adds none and is an error.

Run one with::

    powershell -ExecutionPolicy Bypass -File tests\scripts\live_demo.ps1 `
        -Test tests/live/test_live_sw_balloons_auxiliary.py::test_an_auxiliary_view_of_the_chamfer

Collected only with ``SOLIDWORKS_MCP_RUN_REAL_INTEGRATION=1`` on Windows (see
``tests/live/conftest.py``).
"""

from __future__ import annotations

from typing import Any

import pytest

from tests.live.evidence import evidence
from tests.live.test_live_sw_static_simulation import _part_template

MARGIN_MM = 4.3


async def _tools(adapter: Any) -> dict[str, Any]:
    from fastmcp import FastMCP

    from solidworks_mcp.tools.drawing import register_drawing_tools
    from solidworks_mcp.tools.drawing_analysis import register_drawing_analysis_tools

    mcp = FastMCP("balloons-auxiliary-live")
    await register_drawing_tools(mcp, adapter, {})
    await register_drawing_analysis_tools(mcp, adapter, {})
    return {t.name: t.fn for t in await mcp.list_tools()}


async def _call(tool: Any, args: dict[str, Any], label: str) -> dict[str, Any]:
    result = await tool(args)
    evidence(label, result)
    return result


async def _block(adapter: Any, path: str, depth: float) -> None:
    from solidworks_mcp.adapters.base import ExtrusionParameters

    assert (await adapter.create_part(template=_part_template())).is_success
    assert (await adapter.create_sketch("Front")).is_success
    assert (await adapter.add_rectangle(0, 0, 40, 30)).is_success
    assert (await adapter.exit_sketch()).is_success
    assert (await adapter.create_extrusion(ExtrusionParameters(depth=depth))).is_success
    assert (await adapter.save_file(path)).is_success


@pytest.mark.asyncio
async def test_an_auxiliary_view_of_the_chamfer(scratch, tmp_path):
    from solidworks_mcp.adapters.base import ExtrusionParameters

    adapter = scratch.adapter
    tools = await _tools(adapter)
    assert (await adapter.create_part(template=_part_template())).is_success
    assert (await adapter.create_sketch("Front")).is_success
    for line in (
        (0, 0, 60, 0),
        (60, 0, 60, 20),
        (60, 20, 40, 40),
        (40, 40, 0, 40),
        (0, 40, 0, 0),
    ):
        assert (await adapter.add_line(*line)).is_success
    assert (await adapter.exit_sketch()).is_success
    assert (await adapter.create_extrusion(ExtrusionParameters(depth=10))).is_success
    path = str(tmp_path / "aux_plate.SLDPRT")
    assert (await adapter.save_file(path)).is_success
    scratch.written_files.append(path)
    assert (await adapter.create_drawing()).is_success
    placed = await adapter.create_drawing_view(
        {
            "model_path": path,
            "orientation": "front",
            "position_x": 100,
            "position_y": 150,
        }
    )
    assert placed.is_success, placed.error
    assert (await adapter.set_sheet_scale(1, 1)).is_success
    front = str(placed.data["name"])

    aux = await _call(
        tools["create_auxiliary_view"],
        {"view": front, "edge_point_mm": [50, 30, 10]},
        "create_auxiliary_view of the 45-degree edge",
    )
    assert aux["status"] == "success", aux
    data = aux["data"]
    assert data["type"] == "auxiliary" and data["parent"] == front
    assert data["scale"] == "1:1"
    # The view lies square to the edge, turned 45 degrees on the sheet, so its
    # outline is the box round a 70.71 x 10 mm rectangle: (70.71 + 10) / sqrt(2).
    x0, y0, x1, y1 = data["outline_mm"]
    size = [round(x1 - x0 - 2 * MARGIN_MM, 2), round(y1 - y0 - 2 * MARGIN_MM, 2)]
    evidence("auxiliary outline less margin (hand: 57.07 x 57.07 mm)", size)
    assert size == [pytest.approx(57.07, abs=0.5), pytest.approx(57.07, abs=0.5)]
    views = await _call(tools["analyze_drawing_views"], {}, "analyze_drawing_views")
    parent = next(v for v in views["data"]["views"] if v["name"] == front)
    dx = data["position_mm"][0] - parent["position_mm"][0]
    dy = data["position_mm"][1] - parent["position_mm"][1]
    evidence("offset from the front view (on the 45-degree normal: dx = dy)", [dx, dy])
    assert dx > 0 and dx == pytest.approx(dy, abs=0.5)

    off_edge = await _call(
        tools["create_auxiliary_view"],
        {"view": front, "edge_point_mm": [20, 20, 10]},
        "create_auxiliary_view at a point on no edge",
    )
    assert off_edge["status"] == "error" and off_edge["error_type"] == "invalid_input"
    assert views["data"]["count"] == 2


@pytest.mark.asyncio
async def test_balloons_on_an_assembly(scratch, tmp_path):
    adapter = scratch.adapter
    tools = await _tools(adapter)
    plate = str(tmp_path / "bal_plate.SLDPRT")
    brick = str(tmp_path / "bal_block.SLDPRT")
    await _block(adapter, plate, 5)
    await _block(adapter, brick, 20)
    assert (await adapter.create_assembly()).is_success
    assert (await adapter.insert_component(plate, 0.0, 0.0, 0.0)).is_success
    assert (await adapter.insert_component(brick, 0.06, 0.0, 0.0)).is_success
    asm = str(tmp_path / "bal_asm.SLDASM")
    assert (await adapter.save_file(asm)).is_success
    scratch.written_files.extend([plate, brick, asm])
    assert (await adapter.create_drawing()).is_success
    placed = await adapter.create_drawing_view(
        {
            "model_path": asm,
            "orientation": "isometric",
            "position_x": 150,
            "position_y": 150,
        }
    )
    assert placed.is_success, placed.error
    assert (await adapter.set_sheet_scale(1, 1)).is_success
    view = str(placed.data["name"])

    balloons = await _call(
        tools["add_balloons"], {"view": view}, "add_balloons on the assembly view"
    )
    assert balloons["status"] == "success", balloons
    items = sorted(b["item"] for b in balloons["data"]["balloons"])
    evidence("balloon items (hand: 1 and 2, one per part)", items)
    assert items == ["1", "2"] and balloons["data"]["count"] == 2

    again = await _call(
        tools["add_balloons"], {"view": view}, "add_balloons a second time"
    )
    assert again["status"] == "error" and again["error_type"] == "operation_failed"
