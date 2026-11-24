"""surfacing benchmark B1001: what each sketch holds (segments, points, pictures) and its plane."""
import asyncio
from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter
from solidworks_mcp.adapters.solidworks.com_utils import as_list
from solidworks_mcp.adapters.solidworks.weldments import _flag

async def main():
    a = PyWin32Adapter({}); await a.connect()
    m = _flag(a.swApp, "ActiveDoc").ActiveDoc()
    for name in ["Image 1", "Image 2", "Image 3", "Sketch AAA", "Sketch BBB", "Sketch CCC", "Plane1", "Plane2"]:
        f = _flag(_flag(m, "FeatureByName").FeatureByName(name), "GetSpecificFeature2", "GetTypeName2")
        sk = f.GetSpecificFeature2()
        if name.startswith("Plane"):
            pl = _flag(sk, "Transform")
            t = sk.Transform.ArrayData
            print(name, "origin mm", [round(v*1000,3) for v in t[9:12]], "rot", [round(v,3) for v in t[:9]])
            continue
        sk = _flag(sk, "GetSketchSegments", "GetSketchPoints2", "GetSketchPictures")
        segs = as_list(sk.GetSketchSegments())
        pics = as_list(sk.GetSketchPictures())
        xf = _flag(sk.ModelToSketchTransform, "Inverse").Inverse().ArrayData
        print(name, "segments", len(segs), "pictures", len(pics), "sketch->model rot", [round(v,3) for v in xf[:9]], "origin mm", [round(v*1000,3) for v in xf[9:12]])
        for s in segs[:20]:
            s = _flag(s, "GetType", "GetLength")
            print("   seg type", s.GetType(), "len mm", round(s.GetLength()*1000, 3))
asyncio.run(main())
