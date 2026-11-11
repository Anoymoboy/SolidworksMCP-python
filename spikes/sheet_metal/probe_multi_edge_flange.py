"""Probe: one edge flange feature over several edges, with gap and trim side bends.

The sheet metal benchmark C-channel needs three flanges per end (web, top, bottom) that
meet at mitred corners. SOLIDWORKS mitres them only when every edge is in one
edge flange feature: ``InsertSheetMetalEdgeFlange2`` with arrays of edges and
profile sketches. ``IEdgeFlangeFeatureData.GapDistance`` and
``UsePositionTrimSideBends`` are set afterwards through ``ModifyDefinition``.

This builds the 50 x 100 x 50 channel (1.2 mm, R1, 180 long) through the MCP
tools, adds the three end flanges as one feature, and reads the definition
back. Run from the repo root with SolidWorks open and idle::

    $env:PYTHONPATH = "src"
    .venv\\Scripts\\python.exe spikes\\sheet_metal\\probe_multi_edge_flange.py
"""

from __future__ import annotations

import asyncio

from fastmcp import FastMCP

from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter
from solidworks_mcp.adapters.solidworks import sheet_metal as sm
from solidworks_mcp.tools import register_tools


async def main() -> None:
    adapter = PyWin32Adapter({})
    await adapter.connect()
    mcp = FastMCP("probe")
    await register_tools(mcp, adapter, {})
    tools = {t.name: t.fn for t in await mcp.list_tools()}

    await tools["create_part"]({"name": "probe_multi_edge"})
    await tools["create_sketch"]({"plane": "Front"})
    for a, b in (((50, 100), (0, 100)), ((0, 100), (0, 0)), ((0, 0), (50, 0))):
        await tools["add_line"]({"x1": a[0], "y1": a[1], "x2": b[0], "y2": b[1]})
    await tools["exit_sketch"]()
    base = await tools["create_base_flange"](
        {
            "sketch_name": "Sketch1",
            "thickness_mm": 1.2,
            "bend_radius_mm": 1.0,
            "depth_mm": 180,
        }
    )
    print("base volume", base["data"]["volume_mm3"])

    flange = await tools["add_edge_flange"](
        {
            "edge_points_mm": [[1.2, 50, 0], [25, 98.8, 0], [25, 1.2, 0]],
            "length_mm": 15,
            "one_feature": True,
            "gap_mm": 0.5,
            "trim_side_bends": True,
        }
    )
    print("add_edge_flange:", flange)
    if flange.get("status") != "success":
        return

    def readback() -> dict:
        model = adapter.currentModel
        feature = sm._flag(model, "FeatureByName").FeatureByName(
            flange["data"]["features"][0]
        )
        definition = sm._flag(feature, "GetDefinition").GetDefinition()
        data = sm._flag(definition, "GetEdgeCount")
        bodies = sm._flag(model, "GetBodies2").GetBodies2(0, False)
        return {
            "edge_count": data.GetEdgeCount(),
            "gap_mm": data.GapDistance * 1000,
            "trim_side_bends": data.UsePositionTrimSideBends,
            "solid_bodies": len(bodies) if bodies else 0,
        }

    result = adapter._handle_com_operation("probe_readback", readback)
    print("readback:", result.status, result.data, result.error)


if __name__ == "__main__":
    asyncio.run(main())
