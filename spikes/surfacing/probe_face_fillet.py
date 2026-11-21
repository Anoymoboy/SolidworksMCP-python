"""Probe: face fillet between two surface bodies via ISimpleFilletFeatureData2; composite curve."""
from __future__ import annotations
import asyncio, traceback
import pythoncom
from win32com.client import VARIANT
from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter
from solidworks_mcp.adapters.solidworks.com_utils import as_list
from solidworks_mcp.adapters.solidworks.weldments import _flag
from probe_basic import sel, sheets
from probe_select_kinds import selinfo
from probe_knit_fill import sdata, bodies
from probe_trim_extend import extrude
from probe_fillet_curves import iso, tree

def disp(objs):
    return VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_DISPATCH, list(objs))

async def two(a, wall_x=30):
    assert (await a.create_part()).is_success
    await a.create_sketch("Top"); await a.add_rectangle(0, -20, 40, 20); await a.exit_sketch()
    await a.create_sketch("Front"); await a.add_line(wall_x, 0, wall_x, 30); await a.exit_sketch()
    m = _flag(a.currentModel, "ClearSelection2", "InsertPlanarRefSurface")
    sel(m, "Sketch1"); m.InsertPlanarRefSurface(); m.ClearSelection2(True)
    sel(m, "Sketch2"); extrude(m, 0.02); m.ClearSelection2(True); iso(m)
    return m

async def main():
    a = PyWin32Adapter({}); await a.connect(); app = a.swApp
    for r1, r2 in ((False, False), (True, False), (False, True), (True, True)):
        m = await two(a)
        fm = _flag(m.FeatureManager, "CreateDefinition", "CreateFeature")
        try:
            d = _flag(fm.CreateDefinition(1), "Initialize", "SetFaces")
            d.Initialize(2)
            faces = {}
            for bd in bodies(m):
                faces[bd.Name] = as_list(_flag(bd, "GetFaces").GetFaces())[0]
            d.DefaultRadius = 0.005
            print("setfaces", d.SetFaces(1, disp([faces["Surface-Plane1"]])), d.SetFaces(2, disp([faces["Surface-Extrude1"]])))
            d.ConicTypeForCrossSectionProfile = 0
            print("cnt", 0)
            d.TrimAndAttachSurfaces = True
            for nm, v in (("ReverseFaceNormal", None),):
                pass
            try:
                d.SetReverseFaceNormal = None
            except Exception: pass
            if False:
                try:
                    import win32com.client
                    d._oleobj_.Invoke(d._olerepr_.propMapPut["ReverseFaceNormal"].dispid if "ReverseFaceNormal" in d._olerepr_.propMapPut else 0, 0, 4, 0, 0 if r1 else 1, True)
                except Exception as ex: print("rev", ex)
            f = fm.CreateFeature(d)
            print("face fillet data rev", r1, r2, f is not None, sheets(m))
        except Exception: traceback.print_exc()
        app.CloseAllDocuments(True)

if __name__ == "__main__":
    asyncio.run(main())
