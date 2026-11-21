"""Probe phase 3: move face translate/rotate by params, face fillet sides, cut with a surface."""
from __future__ import annotations
import asyncio, math, traceback
import pythoncom
from win32com.client import VARIANT
from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter
from solidworks_mcp.adapters.base import ExtrusionParameters
from solidworks_mcp.adapters.solidworks.com_utils import as_list
from solidworks_mcp.adapters.solidworks.weldments import _flag, _dispatch_array
from solidworks_mcp.adapters.solidworks.weldment_corners import _out_long
from probe_basic import sheets, solids
from probe_knit_fill import sdata

def dbl(v):
    return VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_R8, [float(x) for x in v])

async def block(a):
    await a.create_part()
    await a.create_sketch("Top"); await a.add_rectangle(0, 0, 40, 30); await a.exit_sketch()
    await a.create_extrusion(ExtrusionParameters(depth=20))
    return _flag(a.currentModel, "ClearSelection2")

def boxes(m, kind=0):
    return [(b.Name, [round(v*1000, 2) for v in _flag(b, 'GetBodyBox').GetBodyBox()]) for b in as_list(_flag(m, 'GetBodies2').GetBodies2(kind, False))]

async def main():
    a = PyWin32Adapter({}); await a.connect(); app = a.swApp
    # translate by params (no reference), face = +X end (x=40)
    for label, args in (("translate params", (1, False, 0.0, 0.0, dbl([0.005, 0, 0]), None, 0, 0.0)),
                        ("translate distance no ref", (1, False, 0.0, 0.005, None, None, 0, 0.0)),
                        ("rotate params", (2, False, 0.0, 0.0, None, dbl([0.04, 0, 0, 0, 0, math.radians(10)]), 0, 0.0))):
        m = await block(a); m.ClearSelection2(True)
        face = a._sf_pick(m, "face", [40, 10, -15])
        a._sf_select_entity(m, face, 1)
        try:
            f = _flag(m.FeatureManager, "InsertMoveFace3").InsertMoveFace3(*args)
            print(label, f is not None, solids(m), boxes(m))
        except Exception: traceback.print_exc()
        app.CloseAllDocuments(True)
    # face fillet sides: plane (y=0, z -20..20, x 0..40) + wall at x=30 (y 0..30, z 0..20)
    for r1, r2 in ((False, False), (True, False), (False, True), (True, True)):
        await a.create_part()
        await a.create_sketch("Top"); await a.add_rectangle(0, -20, 40, 20); await a.exit_sketch()
        await a.create_sketch("Front"); await a.add_line(30, 0, 30, 30); await a.exit_sketch()
        await a.create_planar_surface("Sketch1"); await a.create_extruded_surface("Sketch2", 20)
        m = a.currentModel
        fm = _flag(m.FeatureManager, "CreateDefinition", "CreateFeature")
        d = _flag(fm.CreateDefinition(1), "Initialize", "SetFaces", "SetReverseFaceNormal", "ReverseFaceNormal")
        d.Initialize(2)
        f1 = a._sf_pick(m, "face", [10, 0, 10]); f2 = a._sf_pick(m, "face", [30, 15, 10])
        d.SetFaces(1, _dispatch_array([f1])); d.SetFaces(2, _dispatch_array([f2]))
        d.ConicTypeForCrossSectionProfile = 0
        d.DefaultRadius = 0.005
        d.TrimAndAttachSurfaces = True
        try:
            d.SetReverseFaceNormal(1, r1); d.SetReverseFaceNormal(2, r2)
        except Exception as ex: print("rev err", ex)
        f = fm.CreateFeature(d)
        print("face fillet", r1, r2, f is not None, sheets(m), boxes(m, 1))
        app.CloseAllDocuments(True)
    # cut with surface: block cut by planar surface at y=10 spanning beyond
    for flip in (False, True):
        m = await block(a)
        await a.create_sketch("Top"); await a.add_rectangle(-10, -10, 50, 40); await a.exit_sketch()
        # offset the planar up: use Front-plane line extruded instead: horizontal line at y=10
        await a.create_sketch("Front"); await a.add_line(-10, 10, 50, 10); await a.exit_sketch()
        await a.create_extruded_surface("Sketch3", 60, "mid_plane")
        m = _flag(a.currentModel, "ClearSelection2"); m.ClearSelection2(True)
        a._sf_select_body(m, a._sf_sheet_body(m, "Surface-Extrude1"), 0)
        err = _out_long()
        bodies = as_list(_flag(m, "GetBodies2").GetBodies2(0, False))
        f = _flag(m.FeatureManager, "InsertCutSurface").InsertCutSurface(flip, 0, True, False, _dispatch_array(bodies), err)
        print("cut flip", flip, f is not None, getattr(err, "value", err), solids(m))
        app.CloseAllDocuments(True)

if __name__ == "__main__":
    asyncio.run(main())
