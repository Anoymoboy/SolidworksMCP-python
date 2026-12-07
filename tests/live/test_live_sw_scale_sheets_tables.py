r"""Scaling a part, renaming and reordering sheets, general tables (add-scale-sheets-tables), on real SolidWorks.

A 20 x 10 x 30 mm box (6 000 mm^3) is scaled (1, 2, 3) about its centroid:
36 000 mm^3 (x6); a factor of 0 is refused. A drawing gets a second sheet,
renamed "Details" and moved first; a duplicate name is refused. A 3 x 2
table goes on the sheet and reads back cell for cell.

Run with::

    powershell -ExecutionPolicy Bypass -File tests\scripts\live_demo.ps1 `
        -Test tests/live/test_live_sw_scale_sheets_tables.py::test_scale_sheets_and_a_table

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
    from solidworks_mcp.tools.part_features import register_part_feature_tools

    mcp = FastMCP("scale-sheets-tables-live")
    await register_drawing_tools(mcp, adapter, {})
    await register_part_feature_tools(mcp, adapter, {})
    return {t.name: t.fn for t in await mcp.list_tools()}


async def _call(tool: Any, args: dict[str, Any], label: str) -> dict[str, Any]:
    result = await tool(args)
    evidence(label, result)
    return result


@pytest.mark.asyncio
async def test_scale_sheets_and_a_table(scratch):
    from solidworks_mcp.adapters.base import ExtrusionParameters

    adapter = scratch.adapter
    tools = await _tools(adapter)
    assert (await adapter.create_part(template=_part_template())).is_success
    assert (await adapter.create_sketch("Front")).is_success
    assert (await adapter.add_rectangle(0, 0, 20, 10)).is_success
    assert (await adapter.exit_sketch()).is_success
    assert (await adapter.create_extrusion(ExtrusionParameters(depth=30))).is_success

    scaled = await _call(
        tools["scale_body"], {"factor": [1, 2, 3], "about": "centroid"}, "scale"
    )
    zero = await _call(tools["scale_body"], {"factor": 0}, "scale by 0 (refused)")

    assert (await adapter.create_drawing()).is_success
    assert (await adapter.add_sheet()).is_success
    renamed = await _call(
        tools["rename_sheet"], {"name": "Sheet2", "new_name": "Details"}, "rename"
    )
    dup = await _call(
        tools["rename_sheet"],
        {"name": "Sheet1", "new_name": "details"},
        "dup (refused)",
    )
    order = await _call(
        tools["reorder_sheets"], {"order": ["Details", "Sheet1"]}, "reorder"
    )
    rows = [["Item", "Qty"], ["Bolt M6", "4"], ["Nut M6", "4"]]
    table = await _call(
        tools["add_general_table"], {"rows": rows, "position_mm": [30, 250]}, "table"
    )

    assert scaled["data"]["volume_before_mm3"] == pytest.approx(6000.0)
    assert scaled["data"]["volume_after_mm3"] == pytest.approx(36000.0)
    assert zero["status"] == "error" and zero["error_type"] == "invalid_input"
    assert renamed["data"]["name"] == "Details"
    assert dup["status"] == "error"
    assert [s["name"] for s in order["data"]["sheets"]] == ["Details", "Sheet1"]
    assert table["data"]["cells"] == rows
