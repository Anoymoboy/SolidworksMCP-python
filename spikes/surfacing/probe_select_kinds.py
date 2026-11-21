"""Probe: which selection makes thicken / knit work (body Select2, SelectByID2 SURFACEBODY, faces)."""
from __future__ import annotations
import asyncio, traceback
import pythoncom
import win32com.client as w
from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter
from solidworks_mcp.adapters.solidworks.com_utils import as_list
from solidworks_mcp.adapters.solidworks.weldments import _flag
from probe_basic import sel, sheets, solids

NULL = w.VARIANT(pythoncom.VT_DISPATCH, None)

def selinfo(m):
    sm = _flag(m.SelectionManager, "GetSelectedObjectCount2", "GetSelectedObjectType3", "GetSelectedObjectMark")
    n = sm.GetSelectedObjectCount2(-1)
    return [(sm.GetSelectedObjectType3(i, -1), sm.GetSelectedObjectMark(i)) for i in range(1, n + 1)]

async def arc_surface(a):
    assert (await a.create_part()).is_success
    await a.create_sketch("Front")
    await a.add_arc(0, 0, -40, 0, 40, 0)
    await a.exit_sketch()
    m = _flag(a.currentModel, "ClearSelection2")
    sel(m, "Sketch1")
    fm = _flag(m.FeatureManager, "FeatureExtruRefSurface3", "FeatureBossThicken")
    fm.FeatureExtruRefSurface3(True, False, 0, 0.0, 0, 0, 0.05, 0.0, False, False,
                               False, False, 0.0, 0.0, False, False, False, False,
                               False, False, False, False)
    m.ClearSelection2(True)
    return m, fm

async def main():
    a = PyWin32Adapter({}); await a.connect()
    # A: SelectByID2 SURFACEBODY
    for how in ("byid", "byid_mark1", "face", "feature"):
        m, fm = await arc_surface(a)
        ext = _flag(m.Extension, "SelectByID2")
        if how.startswith("byid"):
            ok = ext.SelectByID2("Surface-Extrude1", "SURFACEBODY", 0, 0, 0, False, 1 if how.endswith("1") else 0, NULL, 0)
        elif how == "face":
            b = as_list(_flag(m, "GetBodies2").GetBodies2(1, False))[0]
            face = as_list(_flag(b, "GetFaces").GetFaces())[0]
            sd = _flag(m.SelectionManager, "CreateSelectData").CreateSelectData()
            ok = _flag(face, "Select4").Select4(False, sd)
        else:
            ok = sel(m, "Surface-Extrude1")
        print(how, "selected", ok, selinfo(m))
        try:
            f = fm.FeatureBossThicken(0.002, 0, 0, False, True, True, True)
            print("  thicken", f is not None, solids(m))
        except Exception:
            traceback.print_exc()

if __name__ == "__main__":
    asyncio.run(main())
