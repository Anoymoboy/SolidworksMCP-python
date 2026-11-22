"""B again: edges first, then the 2D line by SelectByID2 SKETCHSEGMENT; also edges + line as a composite curve."""
import asyncio
import pythoncom, win32com.client as w
from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter
from solidworks_mcp.adapters.solidworks.com_utils import as_list
from solidworks_mcp.adapters.solidworks.weldments import _flag

async def main():
    a = PyWin32Adapter({}); await a.connect()
    m = _flag(a.swApp, "ActiveDoc").ActiveDoc(); a.currentModel = m
    _flag(m, "ClearSelection2", "InsertPlanarRefSurface", "InsertCompositeCurve")
    null = w.VARIANT(pythoncom.VT_DISPATCH, None)
    ext = _flag(m.Extension, "SelectByID2")
    def sel(mark):
        m.ClearSelection2(True)
        for p in ([130, 0, 0], [160, 0, 15], [130, 0, 30]):
            a._sf_select_entity(m, a._sf_pick(m, "edge", p), mark)
        return ext.SelectByID2("", "EXTSKETCHSEGMENT", 0.1, 0, 0.015, True, mark, null, 0) or \
            ext.SelectByID2("", "SKETCHSEGMENT", 0.1, 0, 0.015, True, mark, null, 0)
    print("seg selected", sel(0))
    before = {b["name"] for b in a._sf_surface_bodies(m)}
    m.InsertPlanarRefSurface()
    print("B edges-first", [b["area_mm2"] for b in a._sf_surface_bodies(m) if b["name"] not in before])
    print("seg selected", sel(1))
    feats = len(a._sf_tree(m))
    m.InsertCompositeCurve()
    print("composite built", len(a._sf_tree(m)) > feats)
asyncio.run(main())
