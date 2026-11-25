"""Surfacing benchmark D1001: every segment of the given sketches, in model mm, plus body boxes."""
import asyncio, sys
from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter
from solidworks_mcp.adapters.solidworks.com_utils import as_list
from solidworks_mcp.adapters.solidworks.weldments import _flag

def tm(xf, p):
    r, o = xf[:9], xf[9:12]
    x, y, z = p
    return [round(1000 * (x * r[0] + y * r[3] + z * r[6] + o[0]), 3),
            round(1000 * (x * r[1] + y * r[4] + z * r[7] + o[1]), 3),
            round(1000 * (x * r[2] + y * r[5] + z * r[8] + o[2]), 3)]

async def main():
    a = PyWin32Adapter({}); await a.connect()
    m = _flag(a.swApp, "ActiveDoc").ActiveDoc()
    for name in sys.argv[1:]:
        sk = _flag(_flag(_flag(m, "FeatureByName").FeatureByName(name), "GetSpecificFeature2").GetSpecificFeature2(), "GetSketchSegments", "GetSketchPoints2", "Is3D")
        xf = _flag(sk.ModelToSketchTransform, "Inverse").Inverse().ArrayData
        print("==", name, "3D" if sk.Is3D() else "2D", "x-axis", [round(v,3) for v in xf[0:3]], "y-axis", [round(v,3) for v in xf[3:6]], "origin", [round(v*1000,3) for v in xf[9:12]])
        for i, s in enumerate(as_list(sk.GetSketchSegments())):
            s = _flag(s, "GetType", "GetLength")
            t = s.GetType()
            info = f"  {i} type {t} len {round(s.GetLength()*1000,3)} constr {s.ConstructionGeometry}"
            if t == 3:
                pts = as_list(_flag(s, "GetPoints2").GetPoints2())
                info += " fit " + str([tm(xf, (p.X, p.Y, p.Z)) for p in pts])
            else:
                e = _flag(s, "GetStartPoint2", "GetEndPoint2")
                sp, ep = e.GetStartPoint2(), e.GetEndPoint2()
                info += f" {tm(xf,(sp.X,sp.Y,sp.Z))} -> {tm(xf,(ep.X,ep.Y,ep.Z))}"
                if t == 1:
                    c = _flag(s, "GetCenterPoint2").GetCenterPoint2()
                    info += f" centre {tm(xf,(c.X,c.Y,c.Z))}"
            print(info)
    for b in as_list(_flag(m, "GetBodies2").GetBodies2(0, False)):
        b = _flag(b, "GetBodyBox", "GetMassProperties")
        print("body", b.Name, [round(v * 1000, 3) for v in b.GetBodyBox()])
asyncio.run(main())
