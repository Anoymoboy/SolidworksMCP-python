"""Probe: Unfold / Fold features (phase 3).

An L channel: a 100 mm leg along x and a 50 mm leg up y, 2 mm thick, R2,
60 mm deep along z (one bend). Select the fixed face and the bend's faces
under a few mark combinations, ``IModelDoc2.InsertSheetMetalUnfold``, check the
body box flattens; cut across the flat bend; ``InsertSheetMetalFold``; check
the box folds back and the cut stays.

Closes only the documents it opened.

    $env:PYTHONPATH = "src;spikes\\sheet_metal"
    .venv\\Scripts\\python.exe spikes\\sheet_metal\\probe_unfold_fold.py
"""

from __future__ import annotations

import asyncio
import math

from fastmcp import FastMCP

from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter
from solidworks_mcp.adapters.solidworks import sheet_metal as sm
from solidworks_mcp.adapters.solidworks.features import _BodyEntityPicker
from solidworks_mcp.tools.sheet_metal import register_sheet_metal_tools


def box(adapter) -> list:
    model = adapter.currentModel
    bodies = sm._flag(model, "GetBodies2").GetBodies2(0, True) or ()
    out = [round(v * 1000, 3) for v in sm._flag(bodies[0], "GetBodyBox").GetBodyBox()]
    return [len(bodies), out, adapter._sm_volume()]


def faces(adapter) -> list:
    model = adapter.currentModel
    body = sm._flag(model, "GetBodies2").GetBodies2(0, True)[0]
    out = []
    for f in sm._flag(body, "GetFaces").GetFaces():
        f = sm._flag(f, "GetSurface", "GetBox", "Normal")
        s = sm._flag(f.GetSurface(), "IsCylinder", "IsPlane")
        kind = "cyl" if s.IsCylinder() else ("plane" if s.IsPlane() else "other")
        b = [round(v * 1000, 2) for v in f.GetBox()]
        out.append((kind, b, f))
    return out


def types(adapter) -> list:
    return [adapter._sm_type(f) for f in adapter._sm_features()][-6:]


async def l_channel(adapter, tools) -> None:
    assert (await adapter.create_part()).is_success
    sketch = await adapter.create_sketch("Front")
    assert (await adapter.add_line(0, 0, 100, 0)).is_success
    assert (await adapter.add_line(100, 0, 100, 50)).is_success
    assert (await adapter.exit_sketch()).is_success
    r = await tools["create_base_flange"](
        {"sketch_name": sketch.data, "thickness_mm": 2, "bend_radius_mm": 2, "depth_mm": 60}
    )
    assert r["status"] == "success", r


async def main() -> None:
    a = PyWin32Adapter({})
    await a.connect()
    before = {d["title"] for d in (await a.list_open_documents()).data}
    mcp = FastMCP("p")
    await register_sheet_metal_tools(mcp, a, {})
    tools = {t.name: t.fn for t in await mcp.list_tools()}
    try:
        for fixed_mark, bend_mark in ((0, 1), (1, 2), (0, 0)):
            await l_channel(a, tools)
            model = sm._flag(a.currentModel, "ClearSelection2", "InsertSheetMetalUnfold",
                             "InsertSheetMetalFold", "ForceRebuild3")
            print("start", box(a), types(a))
            fs = faces(a)
            cyl = [f for k, b, f in fs if k == "cyl"]
            print("faces", [(k, b) for k, b, f in fs if k != "plane"])
            # fixed face: the horizontal leg's big planar face (normal +-y)
            fixed = [f for k, b, f in fs if k == "plane" and abs(b[1] - b[4]) < 0.01 and b[3] - b[0] > 50]
            print("fixed candidates", len(fixed), "bend faces", len(cyl))
            picker = _BodyEntityPicker(a)
            model.ClearSelection2(True)
            picker.select(fixed[0], False, fixed_mark)
            for f in cyl:
                picker.select(f, True, bend_mark)
            res = a._attempt(lambda: model.InsertSheetMetalUnfold())
            model.ForceRebuild3(True)
            print("UNFOLD marks", fixed_mark, bend_mark, "->", res, box(a), types(a))
            if types(a)[-1] in ("UnFold", "Unfold", "SMUnfold") or box(a)[1][4] - box(a)[1][1] < 10:
                # cut across the flat bend: a slot through all at x 100..115, z 20..40
                sk = await a.create_sketch("Top")
                print("sketch", sk.is_success, sk.error)
                await a.add_rectangle(95, -40, 120, -20)
                await a.exit_sketch()
                from solidworks_mcp.adapters.base import ExtrusionParameters
                cut = await a.create_cut_extrude(ExtrusionParameters(depth=50, end_condition="ThroughAll", both_directions=True)) if hasattr(a, "create_cut_extrude") else None
                print("CUT", cut and (cut.is_success, cut.error), box(a), types(a))
                fs = faces(a)
                print("flat faces", [(k, b) for k, b, f in fs])
                region = [f for k, b, f in fs if k == "plane" and b[0] >= 95.9 and b[3] <= 100.8 and b[3] - b[0] > 1]
                fixed = [f for k, b, f in fs if k == "plane" and abs(b[1] - b[4]) < 0.01 and b[3] <= 96.1 and b[3] - b[0] > 50]
                print("region faces", len(region), "fixed", len(fixed))
                for label, sel in (
                    ("fixed0+region1", [(fixed[0], 0)] + [(f, 1) for f in region]),
                    ("region1", [(f, 1) for f in region]),
                    ("fixed0", [(fixed[0], 0)]),
                ):
                    fs = faces(a)
                    region = [f for k, b, f in fs if k == "plane" and b[0] >= 95.9 and b[3] <= 100.8 and b[3] - b[0] > 1]
                    fixed = [f for k, b, f in fs if k == "plane" and abs(b[1] - b[4]) < 0.01 and b[3] <= 96.1 and b[3] - b[0] > 50]
                    sel = {"fixed0+region1": [(fixed[0], 1)] + [(f, 0) for f in region],
                           "region1": [(f, 1) for f in region],
                           "fixed0": [(fixed[0], 0)]}[label]
                    model.ClearSelection2(True)
                    for n, (f, m) in enumerate(sel):
                        picker.select(f, n > 0, m)
                    res = a._attempt(lambda: model.InsertSheetMetalFold())
                    model.ForceRebuild3(True)
                    print("FOLD", label, "->", res, box(a))
                    if box(a)[1][4] - box(a)[1][1] > 10:
                        break
                break
    finally:
        for doc in (await a.list_open_documents()).data:
            if doc["title"] not in before:
                a.swApp.CloseDoc(doc["title"])


if __name__ == "__main__":
    asyncio.run(main())
    print(math.pi)
