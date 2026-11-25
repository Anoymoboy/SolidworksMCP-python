"""Surfacing benchmark Q4: mirror the trimmed surface body about the Front plane, knitting
the copy to the original (InsertMirrorFeature2 body mirror, knit on)."""
import asyncio
import pythoncom, win32com.client as w
from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter
from solidworks_mcp.adapters.solidworks.com_utils import as_list
from solidworks_mcp.adapters.solidworks.weldments import _flag

async def main():
    a = PyWin32Adapter({}); await a.connect()
    m = _flag(a.swApp, "ActiveDoc").ActiveDoc()
    null = w.VARIANT(pythoncom.VT_DISPATCH, None)
    _flag(m, "ClearSelection2").ClearSelection2(True)
    ext = _flag(m.Extension, "SelectByID2")
    print("body", ext.SelectByID2("Surface-Trim1", "SURFACEBODY", 0, 0, 0, False, 256, null, 0))
    print("plane", ext.SelectByID2("Front Plane", "PLANE", 0, 0, 0, True, 2, null, 0))
    fm = _flag(m.FeatureManager, "InsertMirrorFeature2")
    f = fm.InsertMirrorFeature2(True, False, False, True, 0)
    print("feature", f is not None)
    for b in as_list(_flag(m, "GetBodies2").GetBodies2(1, False)):
        b = _flag(b, "GetFaces")
        print("body faces", len(as_list(b.GetFaces())))
asyncio.run(main())
