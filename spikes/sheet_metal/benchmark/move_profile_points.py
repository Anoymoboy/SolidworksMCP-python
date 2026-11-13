"""Move profile-sketch points of a flange: python move_profile_points.py <feature> x0,y0=x1,y1 ...  (sketch mm)"""
import sys

import pythoncom
from win32com.client import dynamic

from solidworks_mcp.adapters import sw_type_info as sti


def f(obj, *names):
    if obj is not None:
        sti.flag_members(obj, *names)
    return obj


pythoncom.CoInitialize()
sw = dynamic.Dispatch(pythoncom.GetActiveObject("SldWorks.Application").QueryInterface(pythoncom.IID_IDispatch))
model = f(__import__("docpick").pick(sw), "FeatureByName", "EditSketch", "InsertSketch2", "ClearSelection2", "ForceRebuild3", "SetAddToDB")
feat = f(model.FeatureByName(sys.argv[1]), "GetFirstSubFeature")
sub = f(feat.GetFirstSubFeature(), "GetSpecificFeature2", "Select2")
moves = []
for arg in sys.argv[2:]:
    a, b = arg.split("=")
    moves.append((tuple(float(v) for v in a.split(",")), tuple(float(v) for v in b.split(","))))
sk = f(sub.GetSpecificFeature2(), "GetSketchPoints2")
pts = list(sk.GetSketchPoints2() or ())
model.ClearSelection2(True)
sub.Select2(False, 0)
model.EditSketch()
rm = f(sk.RelationManager, "GetRelations", "DeleteRelation")
for r in list(rm.GetRelations(0) or ()):
    rm.DeleteRelation(r)
model.SetAddToDB(True)
for p in pts:
    f(p, "SetCoords")
    for (ox, oy), (nx, ny) in moves:
        if abs(p.X * 1000 - ox) < 1e-3 and abs(p.Y * 1000 - oy) < 1e-3:
            print("move", (ox, oy), "->", (nx, ny), p.SetCoords(nx / 1000, ny / 1000, 0.0))
model.SetAddToDB(False)
model.InsertSketch2(True)
model.ForceRebuild3(False)
pts = list(f(sub.GetSpecificFeature2(), "GetSketchPoints2").GetSketchPoints2() or ())
print("points now:", [(round(p.X * 1000, 3), round(p.Y * 1000, 3)) for p in pts])
