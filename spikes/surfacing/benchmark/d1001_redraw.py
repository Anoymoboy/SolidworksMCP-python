"""Redraw Sketch4's ellipse with its major axis (15) along y."""
import asyncio
from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter
from solidworks_mcp.adapters.solidworks.com_utils import as_list
from solidworks_mcp.adapters.solidworks.weldments import _flag
from solidworks_mcp.adapters.solidworks.surface_faces import _null_callout
async def main():
    a = PyWin32Adapter({}); await a.connect()
    m = _flag(a.swApp, "ActiveDoc").ActiveDoc()
    _flag(m, "FeatureByName", "ClearSelection2", "EditSketch", "EditDelete")
    f = _flag(m.FeatureByName("Sketch4"), "Select2", "GetSpecificFeature2")
    m.ClearSelection2(True); f.Select2(False, 0); m.EditSketch()
    sk = _flag(f.GetSpecificFeature2(), "GetSketchSegments")
    m.ClearSelection2(True)
    for s in as_list(sk.GetSketchSegments()):
        _flag(s, "Select4").Select4(True, _null_callout())
    print("delete", m.EditDelete())
    smgr = _flag(m.SketchManager, "CreateEllipse", "InsertSketch")
    e = smgr.CreateEllipse(-0.1, 0, 0, -0.1, 0.0075, 0, -0.095, 0, 0)
    print("ellipse", e is not None)
    smgr.InsertSketch(True)
asyncio.run(main())
