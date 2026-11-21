"""Probe: face fillet between two surfaces, edge fillet on a knitted surface, delete face,
projected curve, composite curve, helix, split line, cut with surface."""
from __future__ import annotations
import asyncio, math, traceback
from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter
from solidworks_mcp.adapters.base import ExtrusionParameters
from solidworks_mcp.adapters.solidworks.com_utils import as_list
from solidworks_mcp.adapters.solidworks.weldments import _flag
from probe_basic import sel, sheets, solids
from probe_select_kinds import NULL, selinfo
from probe_knit_fill import sdata, bodies
from probe_trim_extend import extrude

def tree(m):
    out = []; f = _flag(m, "FirstFeature").FirstFeature()
    while f:
        f = _flag(f, "GetNextFeature", "GetTypeName2"); out.append((f.Name, f.GetTypeName2())); f = f.GetNextFeature()
    return out

def iso(m):
    _flag(m, "ShowNamedView2", "ViewZoomtofit2", "ForceRebuild3"); m.ShowNamedView2("*Isometric", 7); m.ViewZoomtofit2(); m.ForceRebuild3(True)

async def lshape(a):
    """Two planar-ish extruded surfaces meeting at an edge: Front sketch L (two lines) extruded 30."""
    assert (await a.create_part()).is_success
    await a.create_sketch("Front"); await a.add_line(0, 0, 40, 0); await a.add_line(40, 0, 40, 30); await a.exit_sketch()
    m = _flag(a.currentModel, "ClearSelection2")
    sel(m, "Sketch1"); extrude(m, 0.03); m.ClearSelection2(True); iso(m)
    return m

async def main():
    a = PyWin32Adapter({}); await a.connect(); app = a.swApp
    if False:
      pass
    # edge fillet on surface body: interior edge at x=40,y=0
    m = await lshape(a)
    print("L", sheets(m))
    b = bodies(m)[0]
    edge = None
    for e in as_list(_flag(b, "GetEdges").GetEdges()):
        e = _flag(e, "GetStartVertex", "GetEndVertex", "Select4")
        ps = [_flag(v, "GetPoint").GetPoint() for v in (e.GetStartVertex(), e.GetEndVertex())]
        if all(abs(p[0] - 0.04) < 1e-6 and abs(p[1]) < 1e-6 for p in ps): edge = e
    m.ClearSelection2(True); edge.Select4(False, sdata(m, 1))
    fm = _flag(m.FeatureManager, "FeatureFillet3")
    try:
        f = fm.FeatureFillet3(195, 0.005, 0.0, 0.0, 0, 0, 0, None, None, None, None, None, None, None)
        print("edge fillet on surface", f is not None, sheets(m))
    except Exception: traceback.print_exc()
    app.CloseAllDocuments(True)

    # face fillet between two separate surfaces (planar Top square + extruded wall)
    for marks, flips in (((2, 3), 0), ((2, 3), 2048), ((2, 3), 4096), ((2, 3), 6144)):
        assert (await a.create_part()).is_success
        await a.create_sketch("Top"); await a.add_rectangle(0, -20, 40, 20); await a.exit_sketch()
        await a.create_sketch("Front"); await a.add_line(30, 0, 30, 30); await a.exit_sketch()
        m = _flag(a.currentModel, "ClearSelection2", "InsertPlanarRefSurface")
        sel(m, "Sketch1"); m.InsertPlanarRefSurface(); m.ClearSelection2(True)
        sel(m, "Sketch2"); extrude(m, 0.02, both=True); m.ClearSelection2(True); iso(m)
        print("two surfaces", sheets(m))
        fs = [as_list(_flag(bd, "GetFaces").GetFaces())[0] for bd in bodies(m)]
        for fc, mk in zip(fs, marks):
            _flag(fc, "Select4").Select4(True, sdata(m, mk))
        fm = _flag(m.FeatureManager, "FeatureFillet3")
        try:
            # Ftyp 2 = face fillet
            f = fm.FeatureFillet3(195 | flips, 0.005, 0.0, 0.0, 2, 0, 0, None, None, None, None, None, None, None)
            print("face fillet flips", flips, selinfo(m), f is not None, sheets(m))
        except Exception: traceback.print_exc()
        app.CloseAllDocuments(True)

    # delete face (+ delete and patch) on a solid block, cut with surface
    assert (await a.create_part()).is_success
    await a.create_sketch("Top"); await a.add_rectangle(0, 0, 40, 30); await a.exit_sketch()
    await a.create_extrusion(ExtrusionParameters(depth=20))
    m = _flag(a.currentModel, "ClearSelection2", "InsertDeleteFace2"); iso(m)
    body = as_list(_flag(m, "GetBodies2").GetBodies2(0, False))[0]
    top = [fc for fc in as_list(_flag(body, "GetFaces").GetFaces()) if abs(list(fc.Normal)[1] - 1) < 1e-6][0]
    m.ClearSelection2(True); _flag(top, "Select4").Select4(False, sdata(m, 0))
    try:
        r = m.InsertDeleteFace2(0)
        print("delete face", r, "solids", solids(m), "sheets", sheets(m), tree(m)[-1])
    except Exception: traceback.print_exc()
    app.CloseAllDocuments(True)

    # projected curve (sketch on sketch), composite, helix
    assert (await a.create_part()).is_success
    await a.create_sketch("Top"); await a.add_line(0, 0, 50, -50); await a.exit_sketch()
    await a.create_sketch("Front"); await a.add_arc(25, -40, 0, 0, 50, 0); await a.exit_sketch()
    m = _flag(a.currentModel, "ClearSelection2", "InsertProjectedSketch2", "InsertCompositeCurve")
    sel(m, "Sketch1"); sel(m, "Sketch2", 0, True)
    try:
        r = m.InsertProjectedSketch2(0); print("projected", r, tree(m)[-1])
    except Exception: traceback.print_exc()
    m.ClearSelection2(True)
    await a.create_sketch("Top"); await a.add_circle(0, 0, 10); await a.exit_sketch()
    sel(m, "Sketch3")
    fm = _flag(m.FeatureManager, "InsertHelix")
    try:
        # Reversed, Clockwised, Tapered, Outward, HelixDef(0 pitch&rev?), Height, Pitch, Revolution, TaperAngle, StartAngle
        r = m.InsertHelix(False, True, False, True, 2, 0.05, 0.01, 5, 0.0, 0.0)
        print("helix", r, tree(m)[-1])
    except Exception: traceback.print_exc()
    m.ClearSelection2(True)
    sel(m, "Sketch1"); sel(m, "Sketch2", 0, True)
    try:
        r = m.InsertCompositeCurve(); print("composite", r, tree(m)[-1])
    except Exception: traceback.print_exc()
    app.CloseAllDocuments(True)

if __name__ == "__main__":
    asyncio.run(main())
