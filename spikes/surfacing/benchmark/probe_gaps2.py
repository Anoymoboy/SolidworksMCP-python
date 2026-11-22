"""Variants for B (planar from sketch segment + edges) and C (sketch-guided sweep), on the probe part left by probe_gaps.py."""
import asyncio
from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter
from solidworks_mcp.adapters.solidworks.com_utils import as_list
from solidworks_mcp.adapters.solidworks.weldments import _flag

async def sk(a, plane, lines):
    await a.create_sketch(plane)
    for l in lines:
        await a.add_line(*l)
    await a.exit_sketch()
    return a._last_sketch_name

def new(a, m, before):
    return [(b["name"], b["area_mm2"]) for b in a._sf_surface_bodies(m) if b["name"] not in before]

def segs(m, name):
    f = _flag(m, "FeatureByName").FeatureByName(name)
    s = _flag(_flag(f, "GetSpecificFeature2").GetSpecificFeature2(), "GetSketchSegments")
    return as_list(s.GetSketchSegments())

async def main():
    a = PyWin32Adapter({}); await a.connect()
    m = _flag(a.swApp, "ActiveDoc").ActiveDoc(); a.currentModel = m
    _flag(m, "ClearSelection2", "InsertPlanarRefSurface")
    edges = [a._sf_pick(m, "edge", p) for p in ([130, 0, 0], [160, 0, 15], [130, 0, 30])]
    # B1: 2D Top sketch line, selected as segments, mark 0
    line2d = await sk(a, "Top", [(100, 0, 100, -30)])
    for label, sel in (("feature", "feat"), ("segment", "seg")):
        m.ClearSelection2(True)
        if sel == "feat":
            a._sf_select_feature(m, line2d, 0, append=False)
        else:
            for sg in segs(m, line2d):
                _flag(sg, "Select4"); sg.Select4(True, a._sf_select_data(m, 0))
        for e in edges:
            a._sf_select_entity(m, e, 0)
        before = {b["name"] for b in a._sf_surface_bodies(m)}
        m.InsertPlanarRefSurface()
        print("B 2D", label, new(a, m, before))
    # C variants: twist 0 and 1, guide as 2D Front-plane sketch at z=0
    path = await sk(a, "Front", [(0, 50, 80, 50)])          # y=50 line along x on z=0
    await a.create_3d_sketch(); await a.add_3d_line([0, 50, 0], [0, 60, 0]); await a.exit_sketch()
    prof = a._last_sketch_name
    guide = await sk(a, "Front", [(0, 60, 80, 75)])
    for twist in (0, 1):
        m.ClearSelection2(True)
        a._sf_select_feature(m, prof, 1, append=False)
        a._sf_select_feature(m, path, 4)
        a._sf_select_feature(m, guide, 2)
        before = {b["name"] for b in a._sf_surface_bodies(m)}
        f = _flag(m.FeatureManager, "InsertSweepSurface3").InsertSweepSurface3(False, twist, False, False, 0, 0, 0, True, True, 0.0, True, False, 0.0, 0)
        print("C twist", twist, f is not None, new(a, m, before), "expect 1400")
asyncio.run(main())
