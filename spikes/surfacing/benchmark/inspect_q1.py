"""Read-only: the imported surface's edges and the sketch picture in Sketch123 (surfacing benchmark Q1)."""
from __future__ import annotations
import asyncio
from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter
from solidworks_mcp.adapters.solidworks.com_utils import as_list
from solidworks_mcp.adapters.solidworks.weldments import _flag

async def main():
    a = PyWin32Adapter({}); await a.connect()
    m = _flag(a.swApp, "ActiveDoc").ActiveDoc()
    a.currentModel = m
    print("title", _flag(m, "GetTitle").GetTitle())
    body = as_list(_flag(m, "GetBodies2").GetBodies2(1, False))[0]
    face = as_list(_flag(body, "GetFaces").GetFaces())[0]
    print("face box mm", [round(v * 1000, 3) for v in _flag(face, "GetBox").GetBox()])
    for i, e in enumerate(as_list(_flag(body, "GetEdges").GetEdges())):
        e = _flag(e, "GetCurve", "GetCurveParams3", "GetStartVertex", "GetEndVertex")
        c = _flag(e.GetCurve(), "GetLength3", "Evaluate2", "IsLine")
        p = e.GetCurveParams3()
        t0, t1 = p.UMinValue, p.UMaxValue
        pts = []
        for k in range(9):
            t = t0 + (t1 - t0) * k / 8
            ev = c.Evaluate2(t, 0)
            pts.append([round(v * 1000, 3) for v in ev[:3]])
        length = c.GetLength3(t0, t1) * 1000
        print(f"edge {i}: length {length:.3f} line={c.IsLine()}")
        for q in pts: print("   ", q)
    # sketch picture
    f = _flag(m, "FeatureByName").FeatureByName("123")
    sk = _flag(f, "GetSpecificFeature2").GetSpecificFeature2()
    sk = _flag(sk, "GetSketchPictures", "GetSketchSegments", "GetSketchPoints2")
    print("segments", len(as_list(sk.GetSketchSegments())), "points", len(as_list(sk.GetSketchPoints2())))
    for pic in as_list(sk.GetSketchPictures()):
        pic = _flag(pic, "GetOrigin", "GetSize", "GetFeature")
        print("picture origin", pic.GetOrigin(), "size", pic.GetSize())
        for attr in ("Angle", "Transparency", "FlipHorizontal", "FlipVertical"):
            try: print(" ", attr, getattr(pic, attr))
            except Exception as ex: print(" ", attr, "?", ex)
    ref = _flag(f, "GetSpecificFeature2")
    xf = _flag(sk, "ModelToSketchTransform").ModelToSketchTransform if False else None
    # the sketch's plane
    try:
        t = _flag(sk, "ModelToSketchTransform").ModelToSketchTransform
        print("model->sketch", [round(v, 4) for v in t.ArrayData])
    except Exception as ex: print("xf?", ex)

asyncio.run(main())
