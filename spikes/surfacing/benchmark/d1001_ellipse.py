import asyncio, sys
from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter
from solidworks_mcp.adapters.solidworks.com_utils import as_list
from solidworks_mcp.adapters.solidworks.weldments import _flag
async def main():
    a = PyWin32Adapter({}); await a.connect()
    m = _flag(a.swApp, "ActiveDoc").ActiveDoc()
    sk = _flag(_flag(_flag(m, "FeatureByName").FeatureByName(sys.argv[1]), "GetSpecificFeature2").GetSpecificFeature2(), "GetSketchSegments")
    xf = _flag(sk.ModelToSketchTransform, "Inverse").Inverse().ArrayData
    print("origin", [round(v*1000,3) for v in xf[9:12]], "axes", [round(v,3) for v in xf[:6]])
    for s in as_list(sk.GetSketchSegments()):
        e = _flag(s, "GetCenterPoint2", "GetMajorPoint2", "GetMinorPoint2")
        for nm in ["GetCenterPoint2", "GetMajorPoint2", "GetMinorPoint2"]:
            p = getattr(e, nm)(); print(nm, round(p.X*1000,3), round(p.Y*1000,3))
asyncio.run(main())
