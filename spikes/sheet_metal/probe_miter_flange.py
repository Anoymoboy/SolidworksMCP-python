"""Probe: close a channel end with one Miter Flange (rip gap, trim side bends).

sheet metal benchmark Q1 gives a 0.50 mm gap and "Trim side bends = ON": both are Miter
Flange options (``IMiterFlangeFeatureData.GapDistance`` /
``UsePositionTrimSideBends``). Mitred edge flanges come out about 1 g heavier
than the answer key. This probe builds the 50 x 100 x 50 channel (1.2 mm, R1,
180 long) through the MCP tools, sketches a 15 mm profile line on the open end
face of the bottom flange, selects the outer edge chain at z = 0 and calls
``IFeatureManager.InsertSheetMetalMiterFlange`` with several selection-mark
schemes until one builds.

Run from the repo root with SolidWorks open and idle::

    $env:PYTHONPATH = "src"
    .venv\\Scripts\\python.exe spikes\\sheet_metal\\probe_miter_flange.py
"""

from __future__ import annotations

import asyncio

from fastmcp import FastMCP

from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter
from solidworks_mcp.adapters.solidworks import sheet_metal as sm
from solidworks_mcp.adapters.solidworks.features import _BodyEntityPicker
from solidworks_mcp.tools import register_tools

# Outer edge chain at the z = 0 end: bottom, bend arc, web, bend arc, top (mm).
CHAIN = [(25, 0, 0), (0.644, 0.644, 0), (0, 50, 0), (0.644, 99.356, 0), (25, 100, 0)]
# (sketch mark, edge mark)
MARKS = [(4, 1), (0, 0), (1, 4), (4, 0), (0, 1)]


async def channel(t: dict) -> None:
    await t["create_part"]({"name": "probe_miter"})
    await t["create_sketch"]({"plane": "Front"})
    for a, b in (((50, 100), (0, 100)), ((0, 100), (0, 0)), ((0, 0), (50, 0))):
        await t["add_line"]({"x1": a[0], "y1": a[1], "x2": b[0], "y2": b[1]})
    await t["exit_sketch"]()
    base = await t["create_base_flange"](
        {
            "sketch_name": "Sketch1",
            "thickness_mm": 1.2,
            "bend_radius_mm": 1.0,
            "depth_mm": 180,
        }
    )
    print("base volume", base["data"]["volume_mm3"])


def profile_sketch(adapter) -> str:
    """A 15 mm line on the bottom flange's open end face, from (50, 0, 0) to +y."""
    model = sm._flag(
        adapter.currentModel, "InsertSketch2", "GetActiveSketch2", "ClearSelection2"
    )
    sketch = model.GetActiveSketch2()
    # A plane at x = 50 sketches with its origin at (50, 0, 0) and sketch Y
    # along model Y; the profile sits at z = 0, so sketch X's sign is moot.
    a, b = (0.0, 0.0), (0.0, 0.015)
    mgr = sm._flag(model.SketchManager, "CreateLine")
    line = mgr.CreateLine(a[0], a[1], 0, b[0], b[1], 0)
    print("   active sketch:", sketch is not None, "points:", a, b, "line:", line is not None)
    model.InsertSketch2(True)
    model.ClearSelection2(True)
    finder = sm._flag(model, "FeatureByPositionReverse")
    for i in range(10):  # the Flat-Pattern feature always stays last
        feat = sm._flag(finder.FeatureByPositionReverse(i), "GetTypeName2")
        if feat.GetTypeName2() == "ProfileFeature":
            return str(feat.Name)
    raise RuntimeError("no profile sketch found")


async def main() -> None:
    adapter = PyWin32Adapter({})
    await adapter.connect()
    mcp = FastMCP("probe")
    await register_tools(mcp, adapter, {})
    t = {tool.name: tool.fn for tool in await mcp.list_tools()}
    await channel(t)

    plane = await t["create_reference_plane"]({"face_point": [50, 0.6, 90], "offset": 0})
    print("plane:", plane.get("status"), plane.get("message"))
    plane_name = (plane.get("data") or plane.get("plane") or {}).get("name", "Plane1")
    sk = await t["create_sketch"]({"plane": plane_name})
    print("sketch:", sk.get("status"), sk.get("message"))
    drawn = adapter._handle_com_operation("profile", profile_sketch, adapter)
    print("profile:", drawn.status, drawn.data, drawn.error)
    sketch_name = drawn.data

    def build(sketch_mark: int, edge_mark: int) -> dict:
        model = adapter.currentModel
        before = adapter._sm_volume()
        sel = sm._flag(model.SelectionManager, "CreateSelectData")
        model.ClearSelection2(True)
        sketch_feat = sm._flag(model, "FeatureByName").FeatureByName(sketch_name)
        data = sel.CreateSelectData()
        data.Mark = sketch_mark
        sm._flag(sketch_feat, "Select2").Select2(False, sketch_mark)
        picker = _BodyEntityPicker(adapter)
        for p in CHAIN:
            edge, dist = picker.nearest("GetEdges", tuple(v / 1000 for v in p))
            assert dist * 1000 < 0.05, (p, dist * 1000)
            d = sel.CreateSelectData()
            d.Mark = edge_mark
            sm._flag(edge, "Select4").Select4(True, d)
        fm = sm._flag(model.FeatureManager, "InsertSheetMetalMiterFlange")
        feature = fm.InsertSheetMetalMiterFlange(
            True, 0.0, 0.0005, True, True, 0.5, 0.0, 0.0, 1, True,
            sm.FLANGE_POSITIONS["material_inside"], 0.0, 0.0,
            adapter._sm_bend_allowance(adapter._sm_k_factor()),
        )
        out = {"sketch": sketch_name, "feature": None if feature is None else feature.Name}
        if feature is not None:
            model.ForceRebuild3(True)
            out["added_mm3"] = round(adapter._sm_volume() - before, 2)
            definition = sm._flag(feature, "GetDefinition").GetDefinition()
            out["gap_mm"] = definition.GapDistance * 1000
            out["trim"] = definition.UsePositionTrimSideBends
            out["bodies"] = len(model.GetBodies2(0, False))
            box = sm._flag(model.GetBodies2(0, False)[0], "GetBodyBox").GetBodyBox()
            out["box_mm"] = [round((box[i + 3] - box[i]) * 1000, 2) for i in range(3)]
        return out

    for sketch_mark, edge_mark in MARKS:
        r = adapter._handle_com_operation("probe_miter", build, sketch_mark, edge_mark)
        print(f"marks sketch={sketch_mark} edge={edge_mark}:", r.status, r.data, r.error)
        if r.data and r.data.get("feature"):
            break


if __name__ == "__main__":
    asyncio.run(main())
