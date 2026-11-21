"""Debug: trim with a surface tool through the adapter's pieces; knit to solid options."""
from __future__ import annotations
import asyncio, itertools
from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter
from solidworks_mcp.adapters.solidworks.features import _null_callout
from solidworks_mcp.adapters.solidworks.weldments import _flag
from probe_select_kinds import selinfo
from probe_knit_fill import sdata
from probe_basic import sheets, solids

async def setup(a, mode):
    await a.create_part()
    await a.create_sketch("Top"); await a.add_rectangle(-50, -50, 50, 50); await a.exit_sketch()
    await a.create_sketch("Front"); await a.add_line(0, -30, 0, 30); await a.exit_sketch()
    await a.create_planar_surface("Sketch1")
    if mode == "mid":
        await a.create_extruded_surface("Sketch2", 60, "mid_plane")
    else:
        await a.create_extruded_surface("Sketch2", 120, "mid_plane")
    return a.currentModel

async def main():
    a = PyWin32Adapter({}); await a.connect(); app = a.swApp
    for mode, view in itertools.product(("mid", "through"), (False, True)):
        m = await setup(a, mode)
        m = _flag(m, "ClearSelection2", "ShowNamedView2", "ViewZoomtofit2")
        if view:
            m.ShowNamedView2("*Isometric", 7); m.ViewZoomtofit2()
        m.ClearSelection2(True)
        tool = a._sf_sheet_body(m, "Surface-Extrude1")
        a._sf_select_body(m, tool, 0)
        fm = _flag(m.FeatureManager, "PreTrimSurface", "PostTrimSurface")
        pre = fm.PreTrimSurface(False, True, False, False)
        ext = _flag(m.Extension, "SelectByID2")
        ext.SelectByID2("", "SURFACEBODY", 0.025, 0, 0.01, True, 0, _null_callout(), 0)
        info = selinfo(m)
        f = fm.PostTrimSurface(True)
        print(mode, "iso" if view else "default", pre, info, f is not None, sheets(m))
        app.CloseAllDocuments(True)

    # knit to solid: closed box with different tolerances
    for tol in (0.0001, 0.0000025):
        await a.create_part()
        await a.create_sketch("Top"); await a.add_rectangle(0, 0, 20, 20); await a.exit_sketch()
        await a.create_extruded_surface("Sketch1", 20, cap_ends=True)
        m = a.currentModel
        print("capped", sheets(m))
        await a.create_planar_surface("Sketch1")
        m = _flag(m, "ClearSelection2"); m.ClearSelection2(True)
        for n in ("Surface-Extrude1", "Surface-Plane1"):
            a._sf_select_body(m, a._sf_sheet_body(m, n), 1)
        fm = _flag(m.FeatureManager, "InsertSewRefSurface")
        f = fm.InsertSewRefSurface(False, True, True, tol, tol)
        print("knit tol", tol, f is not None, "solids", solids(m), "sheets", sheets(m))
        app.CloseAllDocuments(True)

if __name__ == "__main__":
    asyncio.run(main())
