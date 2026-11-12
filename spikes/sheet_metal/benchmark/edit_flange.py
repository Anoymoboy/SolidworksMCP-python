"""Edit an edge flange's profile rectangle and relief.

python edit_flange.py <feature> <sketch_x_bottom_mm> <length_mm> [relief_mm]
The profile sketch is a rectangle with corners at sketch x in {x_bottom, x_top}
and y in {0, length}. Points whose |x| is the smaller one move to x_bottom;
points with y > 0 move to y = length.
"""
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
model = f(__import__("docpick").pick(sw), "FeatureByName", "EditSketch", "InsertSketch2", "ClearSelection2",
          "ForceRebuild3", "EditRebuild3", "SetAddToDB")
name, xb, length = sys.argv[1], float(sys.argv[2]) / 1000, float(sys.argv[3]) / 1000
relief = float(sys.argv[4]) / 1000 if len(sys.argv) > 4 else None
feat = f(model.FeatureByName(name), "GetFirstSubFeature", "GetDefinition", "ModifyDefinition")
sub = f(feat.GetFirstSubFeature(), "GetSpecificFeature2", "Select2")
sk = f(sub.GetSpecificFeature2(), "GetSketchPoints2")
pts = list(sk.GetSketchPoints2() or ())
xs = sorted({round(p.X, 6) for p in pts}, key=abs)
print("points before:", [(round(p.X * 1000, 3), round(p.Y * 1000, 3)) for p in pts])
model.ClearSelection2(True)
sub.Select2(False, 0)
model.EditSketch()
rm = f(sk.RelationManager, "GetRelations", "DeleteRelation")
rels = list(rm.GetRelations(0) or ())
print("relations:", len(rels))
for r in rels:
    f(r, "GetRelationType")
    print("  delete type", r.GetRelationType(), rm.DeleteRelation(r))
model.SetAddToDB(True)
for p in pts:
    f(p, "SetCoords")
    nx = xb if (xb != 0 and abs(round(p.X, 6) - xs[0]) < 1e-9) else p.X
    ny = length if p.Y > 1e-9 else p.Y
    ok = p.SetCoords(nx, ny, 0.0)
model.SetAddToDB(False)
model.InsertSketch2(True)
pts = list(f(sub.GetSpecificFeature2(), "GetSketchPoints2").GetSketchPoints2() or ())
print("points after:", [(round(p.X * 1000, 3), round(p.Y * 1000, 3)) for p in pts])
if relief is not None:
    data = f(feat.GetDefinition(), "AccessSelections")
    data.AccessSelections(model, NULL)
    data.UseDefaultBendRelief = False
    data.UseReliefRatio = False
    data.ReliefWidth = relief
    data.ReliefDepth = relief
    print("modify relief:", feat.ModifyDefinition(data, model, NULL))
model.ForceRebuild3(False)
d = feat.GetDefinition()
print("relief now:", d.UseDefaultBendRelief, d.AutoReliefType, d.ReliefWidth, d.ReliefDepth, d.UseReliefRatio)
