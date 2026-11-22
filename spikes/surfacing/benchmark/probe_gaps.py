"""Probe the calls the surfacing-benchmark-gaps change has not verified yet, in a new part:
A conic-rho edge fillet (ISimpleFilletFeatureData2) on an L of two knitted surfaces;
B a planar surface from a 3D-sketch line plus model edges;
C a swept surface with a sketch guide (mark 2)."""
import asyncio
import pythoncom, win32com.client as w
from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter
from solidworks_mcp.adapters.solidworks.com_utils import as_list
from solidworks_mcp.adapters.solidworks.weldments import _flag

async def sk(a, plane, lines):
    await a.create_sketch(plane)
    for l in lines:
        await a.add_line(*l)
    await a.exit_sketch()
    return a._last_sketch_name

async def main():
    a = PyWin32Adapter({}); await a.connect()
    await a.create_part()
    m = a.currentModel
    # A: L of two surfaces: an open L sketch on Front extruded 40 mm
    s = await sk(a, "Front", [(0, 0, 50, 0), (0, 0, 0, 30)])
    r = await a.create_extruded_surface(s, 40.0); print("L", r.is_success, r.error)
    body = a._sf_surface_bodies(m)[0]["name"]
    # the shared edge is the corner line at x=0,y=0 along z
    edge = a._sf_pick(m, "edge", [0, 0, 20])
    fm = _flag(m.FeatureManager, "CreateDefinition", "CreateFeature")
    d = _flag(fm.CreateDefinition(1), "Initialize"); d.Initialize(0)
    d.Edges = w.VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_DISPATCH, [edge])
    d.DefaultRadius = 0.005
    d.ConicTypeForCrossSectionProfile = 1
    d.DefaultConicRhoOrRadius = 0.5
    d.TrimAndAttachSurfaces = True
    f = fm.CreateFeature(d); print("A conic fillet", f is not None, a._sf_surface_bodies(m))
    if f is not None:
        dd = _flag(f, "GetDefinition").GetDefinition()
        print("   conic type", dd.ConicTypeForCrossSectionProfile, "rho", dd.DefaultConicRhoOrRadius)
    # B: U-shaped open extrude on Top: 3 sides of a 60 x 30 rectangle extruded up 20
    s = await sk(a, "Top", [(100, 0, 160, 0), (160, 0, 160, -30), (160, -30, 100, -30)])
    r = await a.create_extruded_surface(s, 20.0); print("U", r.is_success, r.error)
    # bottom loop at y=0: three edges of U + the missing segment (100,0,0)-(100,0,30)
    await a.create_3d_sketch(); await a.add_3d_line([100, 0, 0], [100, 0, 30]); await a.exit_sketch()
    line = a._last_sketch_name
    m.ClearSelection2(True)
    a._sf_select_feature(m, line, 0, append=False)
    for p in ([130, 0, 0], [160, 0, 15], [130, 0, 30]):
        a._sf_select_entity(m, a._sf_pick(m, "edge", p), 0)
    before = {b["name"] for b in a._sf_surface_bodies(m)}
    _flag(m, "InsertPlanarRefSurface").InsertPlanarRefSurface()
    print("B planar", [b for b in a._sf_surface_bodies(m) if b["name"] not in before])
    # C: sweep, sketch guide: path along x on Right? path line on Top from (0,0,100)..(80,0,100)
    path = await sk(a, "Top", [(0, -100, 80, -100)])
    await a.create_3d_sketch(); await a.add_3d_line([0, 0, 100], [0, 10, 100]); await a.exit_sketch()
    prof = a._last_sketch_name
    await a.create_3d_sketch(); await a.add_3d_line([0, 10, 100], [80, 25, 100]); await a.exit_sketch()
    guide = a._last_sketch_name
    m.ClearSelection2(True)
    a._sf_select_feature(m, prof, 1, append=False)
    a._sf_select_feature(m, path, 4)
    a._sf_select_feature(m, guide, 2)
    before = {b["name"] for b in a._sf_surface_bodies(m)}
    fm2 = _flag(m.FeatureManager, "InsertSweepSurface3")
    f = fm2.InsertSweepSurface3(False, 1, False, False, 0, 0, 0, True, True, 0.0, True, False, 0.0, 0)
    print("C sweep", f is not None, [b for b in a._sf_surface_bodies(m) if b["name"] not in before], "expect", (10 + 25) / 2 * 80)
asyncio.run(main())
