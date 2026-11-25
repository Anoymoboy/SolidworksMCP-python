"""Surfacing benchmark Q2: 3 mm curvature-continuous fillet on the shared edge of the knitted
top + side surface (Surface-Knit1). Prints the fillet face area. Nothing is saved."""
import asyncio
import pythoncom, win32com.client as w
from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter
from solidworks_mcp.adapters.solidworks.com_utils import as_list
from solidworks_mcp.adapters.solidworks.weldments import _flag

async def main():
    a = PyWin32Adapter({}); await a.connect()
    m = _flag(a.swApp, "ActiveDoc").ActiveDoc()
    body = as_list(_flag(m, "GetBodies2").GetBodies2(1, False))[0]
    before = {id(f) for f in []}
    faces_before = len(as_list(_flag(body, "GetFaces").GetFaces()))
    shared = None
    for e in as_list(_flag(body, "GetEdges").GetEdges()):
        e = _flag(e, "GetTwoAdjacentFaces2")
        fs = as_list(e.GetTwoAdjacentFaces2())
        if len([f for f in fs if f is not None]) == 2:
            shared = e
    print("shared edge found:", shared is not None)
    fm = _flag(m.FeatureManager, "CreateDefinition", "CreateFeature")
    d = _flag(fm.CreateDefinition(1), "Initialize")
    d.Initialize(0)  # constant radius
    d.Edges = w.VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_DISPATCH, [shared])
    d.DefaultRadius = 0.003
    d.CurvatureContinuous = True
    d.TrimAndAttachSurfaces = True
    d.PropagateToTangentFaces = True
    feat = fm.CreateFeature(d)
    print("feature:", feat is not None and _flag(feat, "Name").Name if feat else None)
    _flag(m, "ForceRebuild3").ForceRebuild3(True)
    for b in as_list(_flag(m, "GetBodies2").GetBodies2(1, False)):
        for f in as_list(_flag(b, "GetFaces").GetFaces()):
            f = _flag(f, "GetArea", "GetFeature")
            ft = f.GetFeature(); n = _flag(ft, "Name").Name if ft else "?"
            print(n, round(f.GetArea() * 1e6, 3))
asyncio.run(main())
