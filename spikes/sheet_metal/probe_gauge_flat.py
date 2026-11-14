"""Probe: gauge table on an existing part, and a flat pattern overlap check (phase 8).

- ``gauge``: a 100 x 60 x 3 mm plate (R3, K 0.4) with a 30 mm flange; apply
  the aluminium metric sample table's Gauge 14 to Base-Flange1 through
  IBaseFlangeFeatureData (UseGaugeTable, GaugeTablePath, ThicknessTableName,
  TableRadius); read thickness, radius, K, bodies, flat.
- ``overlap``: an L-shaped 2 mm plate with 40 mm flanges on both inner edges
  of its notch, which unfold onto each other; flatten, compare flat and
  folded volume, list the flat body's faces on the top plane and the flat
  body box; then the same with 10 mm flanges (no overlap).

Closes only the documents it opened.

    $env:PYTHONPATH = "src;spikes\\sheet_metal"
    .venv\\Scripts\\python.exe spikes\\sheet_metal\\probe_gauge_flat.py gauge
"""

from __future__ import annotations

import asyncio
import sys
from typing import Any

import pythoncom
import win32com.client as w
from fastmcp import FastMCP

from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter
from solidworks_mcp.adapters.solidworks import sheet_metal as sm
from solidworks_mcp.tools.sheet_metal import register_sheet_metal_tools

NULL = w.VARIANT(pythoncom.VT_DISPATCH, None)
ALU = r"C:\Program Files\SOLIDWORKS Corp\SOLIDWORKS\lang\english\Sheet Metal Gauge Tables\sample table - aluminum - metric units.xlsx"


def bodies(a: Any) -> list:
    return list(sm._flag(a.currentModel, "GetBodies2").GetBodies2(0, True) or ())


def outline(a: Any) -> None:
    """The largest planar face's loops as 2D segments; report crossings."""
    import math

    best = None
    for b in bodies(a):
        sm._flag(b, "GetFaces")
        for f in b.GetFaces() or ():
            sm._flag(f, "GetSurface", "GetArea", "GetLoops", "GetFeature")
            s = sm._flag(f.GetSurface(), "IsPlane")
            if s.IsPlane() and (best is None or f.GetArea() > best.GetArea()):
                best = f
    pp = sm._flag(best.GetSurface(), "IsPlane").PlaneParams
    p = list(pp() if callable(pp) else pp)
    n = p[:3]
    u = [1.0, 0.0, 0.0] if abs(n[0]) < 0.9 else [0.0, 1.0, 0.0]
    d = sum(a_ * b_ for a_, b_ in zip(u, n))
    u = [a_ - d * b_ for a_, b_ in zip(u, n)]
    ul = math.sqrt(sum(v * v for v in u))
    u = [v / ul for v in u]
    v = [n[1] * u[2] - n[2] * u[1], n[2] * u[0] - n[0] * u[2], n[0] * u[1] - n[1] * u[0]]
    segs = []
    for loop in best.GetLoops() or ():
        sm._flag(loop, "GetEdges")
        for e in loop.GetEdges() or ():
            sm._flag(e, "GetCurve", "GetCurveParams3", "GetTwoAdjacentFaces2")
            c = sm._flag(e.GetCurve(), "GetTessPts", "IsLine")
            cp = e.GetCurveParams3()
            sp, ep = list(cp.StartPoint), list(cp.EndPoint)
            pts = [sp, ep]
            if not c.IsLine():
                tess = list(c.GetTessPts(0.0001, 0.0001, sp, ep) or ())
                pts = [tess[i:i + 3] for i in range(0, len(tess), 3)]
            names = []
            for face in e.GetTwoAdjacentFaces2() or ():
                feat = sm._flag(face, "GetFeature").GetFeature()
                names.append(str(feat.Name) if feat is not None else None)
            p2 = [(sum(a_ * b_ for a_, b_ in zip(q, u)) * 1000, sum(a_ * b_ for a_, b_ in zip(q, v)) * 1000) for q in pts]
            for i in range(len(p2) - 1):
                segs.append((p2[i], p2[i + 1], tuple(names)))
    print("   outline segments", len(segs), "largest face area", round(best.GetArea() * 1e6, 2))

    def cross(o, a_, b_):
        return (a_[0] - o[0]) * (b_[1] - o[1]) - (a_[1] - o[1]) * (b_[0] - o[0])

    hits = []
    for i in range(len(segs)):
        for j in range(i + 1, len(segs)):
            a1, a2, na = segs[i]
            b1, b2, nb = segs[j]
            shared = any(math.dist(x, y) < 1e-6 for x in (a1, a2) for y in (b1, b2))
            if shared:
                continue
            d1, d2 = cross(b1, b2, a1), cross(b1, b2, a2)
            d3, d4 = cross(a1, a2, b1), cross(a1, a2, b2)
            if (d1 > 0) != (d2 > 0) and (d3 > 0) != (d4 > 0) and min(abs(d1), abs(d2), abs(d3), abs(d4)) > 1e-9:
                hits.append(([round(c, 2) for c in a1 + a2], [round(c, 2) for c in b1 + b2], na, nb))
    print("   crossings", len(hits))
    for h in hits[:6]:
        print("    ", h)


def top_faces(a: Any) -> None:
    for b in bodies(a):
        sm._flag(b, "GetFaces")
        planar = []
        for f in b.GetFaces() or ():
            sm._flag(f, "GetSurface", "GetArea", "GetBox")
            s = sm._flag(f.GetSurface(), "IsPlane")
            if s.IsPlane():
                pp = s.PlaneParams; p = list(pp() if callable(pp) else pp)
                if abs(abs(p[1]) - 1) < 1e-6:
                    box = [round(v * 1000, 2) for v in f.GetBox()]
                    planar.append((round(f.GetArea() * 1e6, 2), round(p[4] * 1000, 3), box))
        for row in sorted(planar, key=lambda r: r[1]):
            print("   y-face area", row[0], "at y", row[1], "box", row[2])


async def main(route: str) -> None:
    a = PyWin32Adapter({})
    await a.connect()
    mcp = FastMCP("p")
    await register_sheet_metal_tools(mcp, a, {})
    t = {tool.name: tool.fn for tool in await mcp.list_tools()}
    try:
        if route == "gauge":
            assert (await a.create_part()).is_success
            sk = await a.create_sketch("Top")
            assert (await a.add_rectangle(-50, -30, 50, 30)).is_success
            assert (await a.exit_sketch()).is_success
            r = await t["create_base_flange"]({"sketch_name": sk.data, "thickness_mm": 3, "bend_radius_mm": 3, "k_factor": 0.4})
            assert r["status"] == "success", r
            r = await t["add_edge_flange"]({"edge_points_mm": [[0, 0, -30]], "length_mm": 30})
            print("flange", r["status"], a._sm_body_box(), a._sm_volume())
            model = sm._flag(a.currentModel, "FeatureByName", "ForceRebuild3")
            feat = sm._flag(model.FeatureByName("Base-Flange1"), "GetDefinition", "ModifyDefinition")
            d = sm._flag(feat.GetDefinition(), "AccessSelections", "ReleaseSelectionAccess", "GetTableThicknesses", "GetTableRadii")
            d.AccessSelections(a.currentModel, NULL)
            ok = False
            try:
                d.UseGaugeTable = True
                d.GaugeTablePath = ALU
                print("gauges", list(d.GetTableThicknesses() or ()))
                d.ThicknessTableName = "Gauge 14"
                print("radii", [round(r * 1000, 3) for r in (d.GetTableRadii("Gauge 14") or ())])
                print("table K", d.TableKFactor, "table thickness", d.TableThickness)
                d.TableRadius = 0.002
                ok = feat.ModifyDefinition(d, a.currentModel, NULL)
                print("modify", ok)
            finally:
                if not ok:
                    d.ReleaseSelectionAccess()
            model.ForceRebuild3(True)
            d = feat.GetDefinition()
            print("now", d.UseGaugeTable, d.ThicknessTableName, "t", d.Thickness, "R", d.BendRadius, "TableR", d.TableRadius, "K", d.TableKFactor, "override", d.OverrideDefaultParameter2 if hasattr(d, "OverrideDefaultParameter2") else "?")
            params = await t["get_sheet_metal_parameters"]()
            print("params", {k: params["data"].get(k) for k in ("thickness_mm", "bend_radius_mm", "k_factor", "gauge", "bend_allowance_type")})
            print("bodies", len(bodies(a)), a._sm_body_box(), a._sm_volume())
            flat = await t["set_sheet_metal_flat"]({"flat": True})
            print("flat", flat["status"], a._sm_body_box())
        else:
            for length in (40, 10):
                assert (await a.create_part()).is_success
                sk = await a.create_sketch("Top")
                pts = [(0, 0), (100, 0), (100, 40), (40, 40), (40, 100), (0, 100)]
                for i, p in enumerate(pts):
                    q = pts[(i + 1) % len(pts)]
                    assert (await a.add_line(p[0], p[1], q[0], q[1])).is_success
                assert (await a.exit_sketch()).is_success
                r = await t["create_base_flange"]({"sketch_name": sk.data, "thickness_mm": 2, "bend_radius_mm": 2})
                assert r["status"] == "success", r
                print("L plate box", a._sm_body_box())
                box = a._sm_body_box()
                zsign = -1 if box[2] < -1 else 1
                for pt in ([70, 0, 40 * zsign], [40, 0, 70 * zsign]):
                    r = await t["add_edge_flange"]({"edge_points_mm": [pt], "length_mm": length})
                    print(" flange at", pt, r["status"], r.get("message"))
                v_folded = a._sm_volume()
                flat = await t["set_sheet_metal_flat"]({"flat": True})
                print(f" length {length}: flat", flat["status"], "box", a._sm_body_box(), "bodies", len(bodies(a)), "vol folded", v_folded, "flat", a._sm_volume())
                top_faces(a)
                outline(a)
                sm._flag(a.swApp, "CloseDoc").CloseDoc(str(sm._flag(a.currentModel, "GetTitle").GetTitle()))
            a.currentModel = None
    finally:
        model = a.currentModel
        if model is not None:
            sm._flag(a.swApp, "CloseDoc").CloseDoc(str(sm._flag(model, "GetTitle").GetTitle()))
        await a.disconnect()


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1] if len(sys.argv) > 1 else "gauge"))
