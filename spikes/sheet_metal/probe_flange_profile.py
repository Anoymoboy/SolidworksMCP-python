"""Probe: edge flange profile edits and per-flange radius (phase 7).

A 100 x 60 x 2 mm plate (Top plane, top face y = 0, R2, K 0.5) with a 40 mm
edge flange on its z = -30 edge. Routes, one per run:

- ``full``: the flange as built; its profile sketch (points, relations).
- ``offset``: delete the profile's relations, move the bottom points 10 / 20 mm
  in (the benchmark's A4001 route); volume against 70 / 100 of the full flange.
- ``keep``: the same move keeping the relations (expected to fail).
- ``trapezoid``: move the top points 15 mm in each side.
- ``polygon``: delete the profile's lines and draw a five-sided outline.
- ``relief``: offsets, then a custom 3 x 4 mm rectangular relief.
- ``radius``: R5 with its own K 0.5 on the flange; flat length against the
  hand calculation.

Closes only the documents it opened.

    $env:PYTHONPATH = "src;spikes\\sheet_metal"
    .venv\\Scripts\\python.exe spikes\\sheet_metal\\probe_flange_profile.py offset
"""

from __future__ import annotations

import asyncio
import math
import sys
from typing import Any

import pythoncom
import win32com.client as w

from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter
from solidworks_mcp.adapters.solidworks import sheet_metal as sm
from solidworks_mcp.tools.sheet_metal import register_sheet_metal_tools
from fastmcp import FastMCP

NULL = w.VARIANT(pythoncom.VT_DISPATCH, None)


def profile(feat: Any) -> tuple[Any, Any]:
    sub = sm._flag(feat.GetFirstSubFeature(), "GetSpecificFeature2", "Select2", "GetTypeName2")
    while sub is not None and sub.GetTypeName2() != "ProfileFeature":
        sub = sm._flag(sub.GetNextSubFeature(), "GetSpecificFeature2", "Select2", "GetTypeName2", "GetNextSubFeature")
    return sub, sm._flag(sub.GetSpecificFeature2(), "GetSketchPoints2", "GetSketchSegments")


def show(feat: Any, label: str) -> None:
    sub, sk = profile(feat)
    pts = [(round(p.X * 1000, 3), round(p.Y * 1000, 3)) for p in sk.GetSketchPoints2() or ()]
    rm = sm._flag(sk.RelationManager, "GetRelations")
    rels = []
    for r in rm.GetRelations(0) or ():
        sm._flag(r, "GetRelationType")
        rels.append(r.GetRelationType())
    print(label, "points", pts, "relations", rels)


def edit(a: Any, feat: Any, mover: Any, keep: bool = False, redraw: list | None = None) -> None:
    model = sm._flag(a.currentModel, "EditSketch", "InsertSketch2", "ClearSelection2",
                     "ForceRebuild3", "SetAddToDB", "EditDelete")
    sub, sk = profile(feat)
    model.ClearSelection2(True)
    sub.Select2(False, 0)
    model.EditSketch()
    if not keep:
        rm = sm._flag(sk.RelationManager, "GetRelations", "DeleteRelation")
        for r in list(rm.GetRelations(0) or ()):
            rm.DeleteRelation(r)
    model.SetAddToDB(True)
    if redraw is not None:
        model.ClearSelection2(True)
        for i, seg in enumerate(sk.GetSketchSegments() or ()):
            sm._flag(seg, "Select4").Select4(i > 0, NULL)
        model.EditDelete()
        man = sm._flag(model.SketchManager, "CreateLine")
        for i, p in enumerate(redraw):
            q = redraw[(i + 1) % len(redraw)]
            man.CreateLine(p[0] / 1000, p[1] / 1000, 0, q[0] / 1000, q[1] / 1000, 0)
    else:
        for p in list(sk.GetSketchPoints2() or ()):
            sm._flag(p, "SetCoords")
            nx, ny = mover(p.X * 1000, p.Y * 1000)
            if (nx, ny) != (p.X * 1000, p.Y * 1000):
                print("  move", (round(p.X * 1000, 3), round(p.Y * 1000, 3)), "->", (nx, ny),
                      p.SetCoords(nx / 1000, ny / 1000, 0.0))
    model.SetAddToDB(False)
    model.InsertSketch2(True)
    model.ForceRebuild3(True)


async def main(route: str) -> None:
    a = PyWin32Adapter({})
    await a.connect()
    mcp = FastMCP("p")
    await register_sheet_metal_tools(mcp, a, {})
    t = {tool.name: tool.fn for tool in await mcp.list_tools()}
    try:
        assert (await a.create_part()).is_success
        sk = await a.create_sketch("Top")
        assert (await a.add_rectangle(-50, -30, 50, 30)).is_success
        assert (await a.exit_sketch()).is_success
        r = await t["create_base_flange"]({"sketch_name": sk.data, "thickness_mm": 2, "bend_radius_mm": 2})
        assert r["status"] == "success", r
        v_plate = a._sm_volume()
        print("plate", a._sm_body_box(), v_plate)
        r = await t["add_edge_flange"]({"edge_points_mm": [[0, 0, -30]], "length_mm": 40})
        print("flange", r["status"], r.get("message"), a._sm_body_box())
        v_full = a._sm_volume() - v_plate
        print("full flange adds", v_full)
        feat = sm._flag(a.currentModel, "FeatureByName").FeatureByName(r["data"]["features"][0])
        sm._flag(feat, "GetFirstSubFeature", "GetDefinition", "ModifyDefinition", "GetErrorCode2")
        show(feat, "before")
        print("type", sm._flag(feat, "GetTypeName2").GetTypeName2(), [sm._flag(g, "GetType").GetType() for g in profile(feat)[1].GetSketchSegments()])
        if route in ("offset", "keep", "relief", "edges"):
            pts = [(p.X * 1000, p.Y * 1000) for p in profile(feat)[1].GetSketchPoints2()]
            xs = sorted({round(x, 6) for x, _ in pts})
            lo, hi = xs[0], xs[-1]
            print("  sketch x range", lo, hi)
            def mover(x, y, lo=lo, hi=hi):
                if abs(x - lo) < 1e-6:
                    return (lo + 10, y)
                if abs(x - hi) < 1e-6:
                    return (hi - 20, y)
                return (x, y)
            edit(a, feat, mover, keep=(route == "keep"))
            if route == "edges":
                data = feat.GetDefinition()
                sm._flag(data, "AccessSelections", "ReleaseSelectionAccess", "GetEdgeCount")
                data.AccessSelections(a.currentModel, NULL)
                try:
                    edges = data.Edges
                    print("  edge count", data.GetEdgeCount(), type(edges))
                    for e in (edges if isinstance(edges, (list, tuple)) else [edges]):
                        sm._flag(e, "GetStartVertex", "GetEndVertex")
                        ends = [[round(v * 1000, 3) for v in sm._flag(x, "GetPoint").GetPoint()] for x in (e.GetStartVertex(), e.GetEndVertex())]
                        print("  base edge", ends)
                    data.OffsetDistance = 0.030
                    print("  modify length", feat.ModifyDefinition(data, a.currentModel, NULL))
                finally:
                    data.ReleaseSelectionAccess()
                a.currentModel.ForceRebuild3(True)
                print("  box after length 30", a._sm_body_box())
            if route == "relief":
                v_off = a._sm_volume()
                data = feat.GetDefinition()
                sm._flag(data, "AccessSelections", "ReleaseSelectionAccess")
                print("  relief before", data.UseDefaultBendRelief, data.AutoReliefType, data.ReliefWidth, data.ReliefDepth, data.UseReliefRatio, data.ReliefRatio)
                data.AccessSelections(a.currentModel, NULL)
                try:
                    data.UseDefaultBendRelief = False
                    data.AutoReliefType = 1
                    data.UseReliefRatio = False
                    data.ReliefWidth = 0.003
                    data.ReliefDepth = 0.004
                    print("  modify", feat.ModifyDefinition(data, a.currentModel, NULL))
                finally:
                    data.ReleaseSelectionAccess()
                d = feat.GetDefinition()
                print("  relief after", d.UseDefaultBendRelief, d.AutoReliefType, d.ReliefWidth, d.ReliefDepth, d.UseReliefRatio)
                print("  relief changes volume by", a._sm_volume() - v_off)
        elif route == "trapezoid":
            pts = [(p.X * 1000, p.Y * 1000) for p in profile(feat)[1].GetSketchPoints2()]
            xs = sorted({round(x, 6) for x, _ in pts})
            lo, hi = xs[0], xs[-1]
            def mover(x, y, lo=lo, hi=hi):
                if y > 1e-6:
                    return ((lo + 15) if abs(x - lo) < 1e-6 else (hi - 15), y)
                return (x, y)
            edit(a, feat, mover)
        elif route == "polygon":
            pts = [(p.X * 1000, p.Y * 1000) for p in profile(feat)[1].GetSketchPoints2()]
            xs = sorted({round(x, 6) for x, _ in pts})
            ys = sorted({round(y, 6) for _, y in pts})
            lo, hi, top = xs[0], xs[-1], ys[-1]
            print("  x", lo, hi, "y", ys)
            poly = [(lo, 0), (hi, 0), (hi, top - 10), (0.5 * (lo + hi), top), (lo, top - 10)]
            edit(a, feat, None, redraw=poly)
        elif route == "radius":
            data = feat.GetDefinition()
            sm._flag(data, "AccessSelections", "ReleaseSelectionAccess", "SetCustomBendAllowance", "GetCustomBendAllowance")
            print("  data", data.UseDefaultBendRadius, data.BendRadius, data.UseDefaultBendAllowance)
            data.AccessSelections(a.currentModel, NULL)
            try:
                data.UseDefaultBendRadius = False
                data.BendRadius = 0.005
                data.UseDefaultBendAllowance = False
                cba = data.GetCustomBendAllowance()
                print("  cba", cba is not None)
                if cba is not None:
                    sm._flag(cba, "Type")
                    cba.Type = 2
                    cba.KFactor = 0.5
                    data.SetCustomBendAllowance(cba)
                print("  modify", feat.ModifyDefinition(data, a.currentModel, NULL))
            finally:
                data.ReleaseSelectionAccess()
            d = feat.GetDefinition()
            print("  after", d.UseDefaultBendRadius, d.BendRadius, d.UseDefaultBendAllowance)
            params = await t["get_sheet_metal_parameters"]()
            print("  part default radius", {k: v for k, v in params.items() if k != "execution_time"})
        if route != "full":
            show(feat, "after")
            dv = a._sm_volume() - v_plate
            print("adds", dv, "ratio to full", dv / v_full, "box", a._sm_body_box())
        flat = await t["set_sheet_metal_flat"]({"flat": True})
        print("flat", flat["status"], a._sm_body_box())
        if route == "radius":
            # 40 mm outer virtual sharp flange, t2: inner leg from the plate's far edge
            r_, t_, k = 5.0, 2.0, 0.5
            ba = math.pi / 2 * (r_ + k * t_)
            ossb = r_ + t_
            print("hand flat (z extent)", 60 - ossb + ba + (40 - ossb))
    finally:
        model = a.currentModel
        if model is not None:
            sm._flag(a.swApp, "CloseDoc").CloseDoc(str(sm._flag(model, "GetTitle").GetTitle()))
        await a.disconnect()


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1] if len(sys.argv) > 1 else "full"))
