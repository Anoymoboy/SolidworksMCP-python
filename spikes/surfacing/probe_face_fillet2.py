"""Probe: FeatureFillet3 face fillet with VARIANT empty arrays; crossing vs touching wall; via SelectByID2 picks."""
from __future__ import annotations
import asyncio, itertools, traceback
import pythoncom
from win32com.client import VARIANT
from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter
from solidworks_mcp.adapters.solidworks.com_utils import as_list
from solidworks_mcp.adapters.solidworks.weldments import _flag
from probe_basic import sel, sheets
from probe_select_kinds import NULL, selinfo
from probe_knit_fill import sdata, bodies
from probe_trim_extend import extrude
from probe_fillet_curves import iso

E = VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_R8, [])

async def two(a, y0):
    assert (await a.create_part()).is_success
    await a.create_sketch("Top"); await a.add_rectangle(0, -20, 40, 20); await a.exit_sketch()
    await a.create_sketch("Front"); await a.add_line(30, y0, 30, 30); await a.exit_sketch()
    m = _flag(a.currentModel, "ClearSelection2", "InsertPlanarRefSurface")
    sel(m, "Sketch1"); m.InsertPlanarRefSurface(); m.ClearSelection2(True)
    sel(m, "Sketch2"); extrude(m, 0.02); m.ClearSelection2(True); iso(m)
    return m

async def main():
    a = PyWin32Adapter({}); await a.connect(); app = a.swApp
    for y0, flips, how in itertools.product((0,), (0, 2048, 4096, 6144), (0, 64, 2, 66, 1024)):
        m = await two(a, y0)
        ext = _flag(m.Extension, "SelectByID2")
        if False:
            ext.SelectByID2("", "FACE", 0.015, 0.0, 0.01, False, 2, NULL, 0)
            ext.SelectByID2("", "FACE", 0.03, 0.015, 0.01, True, 3, NULL, 0)
        else:
            fs = {bd.Name: as_list(_flag(bd, "GetFaces").GetFaces())[0] for bd in bodies(m)}
            _flag(fs["Surface-Plane1"], "Select4").Select4(True, sdata(m, 2))
            _flag(fs["Surface-Extrude1"], "Select4").Select4(True, sdata(m, 3))
        fm = _flag(m.FeatureManager, "FeatureFillet3")
        try:
            f = fm.FeatureFillet3(how | flips, 0.005, 0.0, 0.0, 2, 0, 0, E, E, E, E, E, E, E)
            print(f"y0={y0} flips={flips} how={how}", selinfo(m), f is not None, sheets(m))
        except Exception as ex: print("err", ex)
        app.CloseAllDocuments(True)
        if f is not None: break

if __name__ == "__main__":
    asyncio.run(main())
