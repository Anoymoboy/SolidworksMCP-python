r"""Multi-sheet drawings (add-drawing-sheets), on real SolidWorks.

A 60 x 40 x 10 mm plate is built with the adapter's own tools and saved; a
new drawing gets a front view on Sheet1. The sheet tools then go through MCP
as an agent would call them, each read back:

- `add_sheet` "Parts", A4 at 1:2: two sheets listed, Parts current, A4
  (297 x 210 mm) at 1:2 with no views, Sheet1 keeping its view; a top view
  made next lands on Parts; a name already used is refused;
- `activate_sheet` Sheet1, then `delete_sheet` Parts: one sheet left,
  current, with its view; Parts' view went with it; the only sheet can't be
  deleted.

Run one with::

    powershell -ExecutionPolicy Bypass -File tests\scripts\live_demo.ps1 `
        -Test tests/live/test_live_sw_drawing_sheets.py::test_a_second_sheet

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

    mcp = FastMCP("drawing-sheets-live")
    await register_drawing_tools(mcp, adapter, {})
    return {t.name: t.fn for t in await mcp.list_tools()}


async def _call(tool: Any, args: dict[str, Any] | None, label: str) -> dict[str, Any]:
    result = await (tool() if args is None else tool(args))
    evidence(label, result)
    return result


async def _drawing(scratch: Any, tmp_path: Any) -> str:
    from solidworks_mcp.adapters.base import ExtrusionParameters

    adapter = scratch.adapter
    assert (await adapter.create_part(template=_part_template())).is_success
    assert (await adapter.create_sketch("Front")).is_success
    assert (await adapter.add_rectangle(0, 0, 60, 40)).is_success
    assert (await adapter.exit_sketch()).is_success
    assert (await adapter.create_extrusion(ExtrusionParameters(depth=10))).is_success
    path = str(tmp_path / "sheets_plate.SLDPRT")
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
    return path


def _sheets(reply: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {s["name"]: s for s in reply["data"]["sheets"]}


@pytest.mark.asyncio
async def test_a_second_sheet(scratch, tmp_path):
    adapter = scratch.adapter
    tools = await _tools(adapter)
    path = await _drawing(scratch, tmp_path)

    added = await _call(
        tools["add_sheet"],
        {"name": "Parts", "paper_size": "A4", "scale": "1:2"},
        "add_sheet Parts, A4 at 1:2",
    )
    taken = await _call(tools["add_sheet"], {"name": "Parts"}, "add_sheet Parts again")

    assert added["status"] == "success", added
    sheets = _sheets(added)
    assert added["data"]["current"] == "Parts" and len(sheets) == 2
    parts = sheets["Parts"]
    assert parts["paper_size"] == "A4" and parts["scale"] == "1:2"
    assert [parts["width_mm"], parts["height_mm"]] == [297.0, 210.0]
    assert parts["views"] == [] and len(sheets["Sheet1"]["views"]) == 1
    assert taken["status"] == "error" and taken["error_type"] == "invalid_input"

    top = await adapter.create_drawing_view(
        {"model_path": path, "orientation": "top", "position_x": 100, "position_y": 100}
    )
    assert top.is_success, top.error
    listed = await _call(tools["list_sheets"], None, "list_sheets after a view")
    assert _sheets(listed)["Parts"]["views"] == [top.data["name"]]


@pytest.mark.asyncio
async def test_back_and_delete(scratch, tmp_path):
    adapter = scratch.adapter
    tools = await _tools(adapter)
    path = await _drawing(scratch, tmp_path)
    assert (await tools["add_sheet"]({"name": "Parts", "paper_size": "A4"}))[
        "status"
    ] == "success"
    top = await adapter.create_drawing_view(
        {"model_path": path, "orientation": "top", "position_x": 100, "position_y": 100}
    )
    assert top.is_success, top.error

    back = await _call(
        tools["activate_sheet"], {"name": "Sheet1"}, "activate_sheet Sheet1"
    )
    deleted = await _call(
        tools["delete_sheet"], {"name": "Parts"}, "delete_sheet Parts"
    )
    only = await _call(
        tools["delete_sheet"], {"name": "Sheet1"}, "delete the only sheet"
    )

    assert back["data"]["current"] == "Sheet1"
    assert deleted["status"] == "success", deleted
    assert deleted["data"]["views_removed"] == [top.data["name"]]
    assert (
        list(_sheets(deleted)) == ["Sheet1"] and deleted["data"]["current"] == "Sheet1"
    )
    assert len(_sheets(deleted)["Sheet1"]["views"]) == 1
    assert only["status"] == "error" and only["error_type"] == "invalid_input"
