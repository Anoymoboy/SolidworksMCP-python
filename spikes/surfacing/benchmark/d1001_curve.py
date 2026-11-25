"""Surfacing benchmark D1001: sample a reference curve's segments (model mm)."""
import asyncio, sys
from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter
from solidworks_mcp.adapters.solidworks.com_utils import as_list
from solidworks_mcp.adapters.solidworks.weldments import _flag
from solidworks_mcp.adapters.solidworks.surface_faces import _array

async def main():
    a = PyWin32Adapter({}); await a.connect()
    m = _flag(a.swApp, "ActiveDoc").ActiveDoc()
    rc = _flag(_flag(_flag(m, "FeatureByName").FeatureByName(sys.argv[1]), "GetSpecificFeature2").GetSpecificFeature2(), "GetFirstSegment", "GetSegmentCount")
    print("segments", rc.GetSegmentCount())
    e = rc.GetFirstSegment()
    while e is not None:
        e = _flag(e, "GetCurve", "GetCurveParams3")
        p = e.GetCurveParams3()
        c = _flag(e.GetCurve(), "GetTessPts", "GetLength3")
        pts = c.GetTessPts(1e-5, 1e-4, _array(list(p.StartPoint)), _array(list(p.EndPoint)))
        pts = [[round(v * 1000, 2) for v in pts[i:i+3]] for i in range(0, len(pts), 3)]
        step = max(1, len(pts) // 10)
        print("len", round(c.GetLength3(p.UMinValue, p.UMaxValue) * 1000, 3), pts[::step] + [pts[-1]])
        e = _flag(rc, "GetNextSegment").GetNextSegment(e) if False else None
asyncio.run(main())
