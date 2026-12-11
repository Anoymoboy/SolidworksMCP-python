"""Tool contract gaps from the robot-arm runs, on real SolidWorks.

Through the MCP tools, as an agent calls them:

- ``create_part`` names the new document (``SetTitle2``); the runs' parts
  stayed ``Part12`` whatever ``name`` said.
- ``import_dxf`` right after ``create_part`` replaces that empty part and
  keeps its name instead of leaving it open beside the import.
- ``create_extrusion`` extrudes the sketch ``sketch_name`` names, not the
  one closed last; an unknown name lists the part's sketches.
- A rebuild that fails on the Equations folder names the equation that
  points at a deleted feature's dimension.

Run with::

    powershell -ExecutionPolicy Bypass -File tests\\scripts\\live_demo.ps1 `
        -Test tests/live/test_live_sw_run_gaps.py::test_named_parts_and_dxf_import

Collected only with ``SOLIDWORKS_MCP_RUN_REAL_INTEGRATION=1`` on Windows (see
``tests/live/conftest.py``).
"""

from __future__ import annotations

from typing import Any

import pytest

from tests.live.evidence import evidence
from tests.live.test_live_sw_model_import import _dxf_text


async def _tools(adapter: Any) -> dict[str, Any]:
    from fastmcp import FastMCP

    from solidworks_mcp.tools import register_tools

    mcp = FastMCP("run-gaps")
    await register_tools(mcp, adapter, {})
    return {t.name: t.fn for t in await mcp.list_tools()}


async def _ok(tool: Any, args: dict[str, Any] | None, label: str) -> dict[str, Any]:
    result = await (tool(args) if args is not None else tool())
    evidence(label, result)
    assert result["status"] == "success", result
    return result


async def _titles(tools: dict[str, Any]) -> list[str]:
    listed = await tools["list_open_documents"]()
    return [d["title"] for d in listed["documents"]]


@pytest.mark.asyncio
async def test_named_parts_and_dxf_import(scratch, tmp_path):
    tools = await _tools(scratch.adapter)
    named = await _ok(tools["create_part"], {"name": "GapBracket"}, "create_part")
    assert named["part"]["name"] == "GapBracket"
    info = await _ok(tools["get_model_info"], None, "model info")
    assert info["model_info"]["title"].startswith("GapBracket")

    path = tmp_path / "plate.dxf"
    path.write_text(_dxf_text(), newline="\r\n")
    await _ok(tools["create_part"], {"name": "GapPlate"}, "empty part")
    before = await _titles(tools)
    imported = await _ok(tools["import_dxf"], {"file_path": str(path)}, "import_dxf")
    after = await _titles(tools)
    evidence("open documents", {"before": before, "after": after})
    assert imported["data"]["replaced_part"] == "GapPlate"
    assert imported["data"]["title"].startswith("GapPlate")
    assert len(after) == len(before)


@pytest.mark.asyncio
async def test_extrusion_takes_the_named_sketch(scratch):
    tools = await _tools(scratch.adapter)
    await _ok(tools["create_part"], {"name": "GapSketches"}, "part")
    await _ok(tools["create_sketch"], {"plane": "Front"}, "sketch 1")
    await _ok(tools["add_rectangle"], {"x1": 0, "y1": 0, "x2": 40, "y2": 30}, "40x30")
    await _ok(tools["exit_sketch"], None, "exit 1")
    await _ok(tools["create_sketch"], {"plane": "Top"}, "sketch 2")
    await _ok(
        tools["add_circle"], {"center_x": 100, "center_y": 100, "radius": 5}, "r5"
    )
    await _ok(tools["exit_sketch"], None, "exit 2")

    made = await _ok(
        tools["create_extrusion"], {"sketch_name": "Sketch1", "depth": 10}, "extrude"
    )
    assert made["extrusion"]["sketch"] == "Sketch1"
    assert made["measured_change"]["volume_after_mm3"] == pytest.approx(12000, rel=1e-3)

    unknown = await tools["create_extrusion"]({"sketch_name": "Profile", "depth": 5})
    evidence("unknown sketch", unknown)
    assert unknown["status"] == "error"
    assert unknown["error_type"] == "not_found"
    assert "Sketches: Sketch1, Sketch2" in unknown["message"]


@pytest.mark.asyncio
async def test_a_broken_equation_is_named(scratch):
    tools = await _tools(scratch.adapter)
    await _ok(tools["create_part"], {"name": "GapEquations"}, "part")
    await _ok(tools["create_sketch"], {"plane": "Front"}, "sketch")
    await _ok(tools["add_rectangle"], {"x1": 0, "y1": 0, "x2": 40, "y2": 30}, "40x30")
    await _ok(tools["exit_sketch"], None, "exit")
    await _ok(tools["create_extrusion"], {"depth": 10}, "extrude")
    await _ok(tools["add_equation"], {"equation": '"Depth" = 12'}, "variable")
    await _ok(
        tools["add_equation"], {"equation": '"D1@Boss-Extrude1" = "Depth"'}, "driver"
    )
    await _ok(tools["delete_feature"], {"name": "Boss-Extrude1"}, "delete")

    rebuilt = await tools["rebuild_model"]()
    evidence("rebuild", rebuilt)
    assert rebuilt["status"] == "error"
    folder = next(e for e in rebuilt["data"]["errors"] if e["type"] == "EqnFolder")
    assert folder["broken_equations"] == [
        {
            "index": 1,
            "equation": '"D1@Boss-Extrude1" = "Depth"',
            "missing": ["D1@Boss-Extrude1"],
        }
    ]
    assert "row 1" in folder["hint"]
