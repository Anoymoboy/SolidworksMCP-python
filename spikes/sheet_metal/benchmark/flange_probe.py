"""Inspect the latest Edge-Flange: its profile sketch and feature data."""
import sys

import pythoncom
import win32com.client as w
from win32com.client import dynamic

from solidworks_mcp.adapters import sw_type_info as sti


def f(obj, *names):
    if obj is not None:
        sti.flag_members(obj, *names)
    return obj


NULL = w.VARIANT(pythoncom.VT_DISPATCH, None)
pythoncom.CoInitialize()
sw = dynamic.Dispatch(pythoncom.GetActiveObject("SldWorks.Application").QueryInterface(pythoncom.IID_IDispatch))
model = f(__import__("docpick").pick(sw), "FeatureByPositionReverse", "FeatureByName", "GetTitle")
print(model.GetTitle())
name = sys.argv[1]
feat = f(model.FeatureByName(name), "GetTypeName2", "GetDefinition", "GetFirstSubFeature")
print("feature", feat.Name, feat.GetTypeName2())
data = feat.GetDefinition()
for attr in ["BendAngle", "GetFlangeLength", "UseDefaultRelief", "ReliefType", "ReliefWidth",
             "ReliefDepth", "ReliefRatio", "UseReliefRatio", "AutoReliefType", "UseDefaultBendRelief",
             "OffsetType", "OffsetDistance", "UseDefaultBendRadius", "BendRadius", "PositionType",
             "ReliefTearType"]:
    try:
        v = getattr(data, attr)
        print(" ", attr, v)
    except Exception as e:
        print(" ", attr, "ERR", str(e)[:60])
sub = feat.GetFirstSubFeature()
while sub is not None:
    f(sub, "GetTypeName2", "GetSpecificFeature2", "GetNextSubFeature")
    print(" sub", sub.Name, sub.GetTypeName2())
    if sub.GetTypeName2() == "ProfileFeature":
        sk = f(sub.GetSpecificFeature2(), "GetSketchSegments", "GetSketchPoints2")
        xf = sk.ModelToSketchTransform
        f(xf, "Inverse")
        inv = xf.Inverse()
        a = list(inv.ArrayData)
        def tomodel(x, y, z):
            # MathTransform ArrayData: 9 rot, 3 trans, scale
            r = a[:9]; t = a[9:12]; s = a[12]
            mx = (r[0]*x + r[3]*y + r[6]*z) * s + t[0]
            my = (r[1]*x + r[4]*y + r[7]*z) * s + t[1]
            mz = (r[2]*x + r[5]*y + r[8]*z) * s + t[2]
            return [round(v*1000, 3) for v in (mx, my, mz)]
        for seg in sk.GetSketchSegments() or ():
            f(seg, "GetStartPoint2", "GetEndPoint2", "GetType", "ConstructionGeometry")
            sp = seg.GetStartPoint2(); ep = seg.GetEndPoint2()
            print("   seg type", seg.GetType(), "constr", seg.ConstructionGeometry,
                  "start sk", [round(sp.X*1000,3), round(sp.Y*1000,3)], "model", tomodel(sp.X, sp.Y, sp.Z),
                  "end sk", [round(ep.X*1000,3), round(ep.Y*1000,3)], "model", tomodel(ep.X, ep.Y, ep.Z))
    sub = sub.GetNextSubFeature()
