"""surfacing benchmark B1001: spline fit points / ellipse points of AAA/BBB/CCC in model mm."""
import asyncio
from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter
from solidworks_mcp.adapters.solidworks.com_utils import as_list
from solidworks_mcp.adapters.solidworks.weldments import _flag

def tomodel(xf, p):
    r, o = xf[:9], xf[9:12]
    x, y, z = p
    return [round(1000 * (x * r[0] + y * r[3] + z * r[6] + o[0]), 2),
            round(1000 * (x * r[1] + y * r[4] + z * r[7] + o[1]), 2),
            round(1000 * (x * r[2] + y * r[5] + z * r[8] + o[2]), 2)]

async def main():
    a = PyWin32Adapter({}); await a.connect()
    m = _flag(a.swApp, "ActiveDoc").ActiveDoc()
    import sys
    for name in sys.argv[1:] or ["Sketch AAA", "Sketch BBB", "Sketch CCC"]:
        sk = _flag(_flag(_flag(m, "FeatureByName").FeatureByName(name), "GetSpecificFeature2").GetSpecificFeature2(), "GetSketchSegments")
        xf = _flag(sk.ModelToSketchTransform, "Inverse").Inverse().ArrayData
        for i, s in enumerate(as_list(sk.GetSketchSegments())):
            s = _flag(s, "GetType")
            if s.GetType() == 3:
                pts = as_list(_flag(s, "GetPoints2").GetPoints2())
                print(name, i, "spline", len(pts), [tomodel(xf, (p.X, p.Y, p.Z)) for p in pts])
            else:
                e = _flag(s, "GetCenterPoint2", "GetMajorPoint2", "GetMinorPoint2", "GetStartPoint2", "GetEndPoint2")
                for nm in ["GetCenterPoint2", "GetMajorPoint2", "GetMinorPoint2", "GetStartPoint2", "GetEndPoint2"]:
                    p = getattr(e, nm)()
                    print(name, i, nm, tomodel(xf, (p.X, p.Y, p.Z)))
asyncio.run(main())
