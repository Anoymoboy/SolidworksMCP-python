"""Probe: 3D spline, curve through XYZ points, boundary surface (InsertNetBlend type 2),
move face (offset/translate/rotate), face fillet between surfaces, composite + projected curves."""
from __future__ import annotations
import asyncio, math, traceback
import pythoncom
from win32com.client import VARIANT
from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter
from solidworks_mcp.adapters.solidworks.com_utils import as_list
from solidworks_mcp.adapters.solidworks.weldments import _flag
from probe_basic import sel, sheets, solids
from probe_select_kinds import NULL, selinfo
from probe_knit_fill import sdata, bodies

def dbl(vals):
    return VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_R8, [float(v) for v in vals])

async def spline3d(a, pts):
    await a.create_3d_sketch()
    mgr = _flag(a.currentSketchManager, "CreateSpline2")
    seg = mgr.CreateSpline2(dbl([c / 1000 for p in pts for c in p]), False)
    name = a.currentSketch.Name
    await a.exit_sketch()
    return seg is not None, name

async def main():
    a = PyWin32Adapter({}); await a.connect()
    app = a.swApp
    # --- boundary surface between two 3D splines
    assert (await a.create_part()).is_success
    s1 = await spline3d(a, [(0, 0, 0), (25, 10, 0), (50, 0, 0)])
    s2 = await spline3d(a, [(0, 0, 50), (25, -10, 50), (50, 0, 50)])
    print("3d splines", s1, s2)
    m = _flag(a.currentModel, "ClearSelection2")
    fm = _flag(m.FeatureManager, "SetNetBlendCurveData", "SetNetBlendDirectionData", "InsertNetBlend")
    for how in ("feature", ):
        m.ClearSelection2(True)
        sel(m, s1[1], 1); sel(m, s2[1], 1, True)
        print("boundary sel", selinfo(m))
        try:
            fm.SetNetBlendCurveData(0, 0, 0, 0, 1, True)
            fm.SetNetBlendCurveData(0, 1, 0, 0, 1, True)
            fm.SetNetBlendDirectionData(0, 32, 0, False, False)
            fm.SetNetBlendDirectionData(1, 32, 0, False, False)
            f = fm.InsertNetBlend(2, 2, 0, False, 0.0001, False, True, True, True, False,
                                  -1, -1, False, -1, False, False, -1, False, -1, True)
            print("boundary", how, f is not None, sheets(m))
        except Exception: traceback.print_exc()

    # --- curve through XYZ points
    try:
        m.ClearSelection2(True)
        _flag(m, "InsertCurveFileBegin", "InsertCurveFilePoint", "InsertCurveFileEnd")
        m.InsertCurveFileBegin()
        for p in ((0, 0, 0), (20, 30, 10), (40, 0, 20), (60, 30, 30)):
            m.InsertCurveFilePoint(*(c / 1000 for c in p))
        r = m.InsertCurveFileEnd()
        print("curve xyz", r)
        feats = []
        f = _flag(m, "FirstFeature").FirstFeature()
        while f:
            f = _flag(f, "GetNextFeature", "GetTypeName2")
            feats.append((f.Name, f.GetTypeName2()))
            f = f.GetNextFeature()
        print("tree tail", feats[-4:])
    except Exception: traceback.print_exc()
    app.CloseAllDocuments(True)

    # --- move face on a planar surface + solid block
    for move_type, label in ((0, "offset"), (1, "translate"), (2, "rotate")):
        assert (await a.create_part()).is_success
        await a.create_sketch("Top"); await a.add_rectangle(0, 0, 40, 30); await a.exit_sketch()
        from solidworks_mcp.adapters.base import ExtrusionParameters
        await a.create_extrusion(ExtrusionParameters(depth=20))
        m = _flag(a.currentModel, "ClearSelection2", "ShowNamedView2", "ViewZoomtofit2", "ForceRebuild3")
        m.ShowNamedView2("*Isometric", 7); m.ViewZoomtofit2(); m.ForceRebuild3(True)
        before = solids(m)
        body = as_list(_flag(m, "GetBodies2").GetBodies2(0, False))[0]
        top = None; side_edge = None
        for fc in as_list(_flag(body, "GetFaces").GetFaces()):
            fc = _flag(fc, "Normal", "Select4", "GetEdges")
            n = list(fc.Normal) if not callable(fc.Normal) else list(fc.Normal())
            if abs(n[1] - 1) < 1e-6: top = fc
        m.ClearSelection2(True)
        top.Select4(False, sdata(m, 1))
        fm = _flag(m.FeatureManager, "InsertMoveFace3")
        try:
            if move_type == 0:
                f = fm.InsertMoveFace3(0, False, 0.0, 0.005, None, None, 0, 0.0)
            elif move_type == 1:
                _flag(m.FeatureByName("Top Plane"), "Select2").Select2(True, 2)
                f = fm.InsertMoveFace3(1, False, 0.0, 0.005, None, None, 0, 0.0)
            else:
                # rotate about a linear edge on the top face: mark 4
                for e in as_list(top.GetEdges()):
                    e = _flag(e, "GetStartVertex", "GetEndVertex", "Select4")
                    ps = [_flag(v, "GetPoint").GetPoint() for v in (e.GetStartVertex(), e.GetEndVertex())]
                    if all(abs(p[2]) < 1e-6 for p in ps):
                        e.Select4(True, sdata(m, 4)); break
                f = fm.InsertMoveFace3(2, False, math.radians(10), 0.0, None, None, 0, 0.0)
            print("move face", label, selinfo(m), f is not None, before, "->", solids(m))
        except Exception: traceback.print_exc()
        app.CloseAllDocuments(True)

if __name__ == "__main__":
    asyncio.run(main())
