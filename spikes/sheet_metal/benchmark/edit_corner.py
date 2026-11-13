"""Edit the latest closed corner: python edit_corner.py <type 1/2/3> <gap_mm> <ratio> <open_bend 0/1>"""
import sys

import pythoncom
import win32com.client as w
from win32com.client import dynamic

from solidworks_mcp.adapters import sw_type_info as sti


def f(obj, *names):
    sti.flag_members(obj, *names)
    return obj


NULL = w.VARIANT(pythoncom.VT_DISPATCH, None)
pythoncom.CoInitialize()
sw = dynamic.Dispatch(pythoncom.GetActiveObject("SldWorks.Application").QueryInterface(pythoncom.IID_IDispatch))
model = f(__import__("docpick").pick(sw), "FeatureByPositionReverse", "ForceRebuild3")
feat = None
for i in range(8):
    x = f(model.FeatureByPositionReverse(i), "GetTypeName2", "GetDefinition", "ModifyDefinition")
    if x is not None and x.GetTypeName2() == "CornerFeat":
        feat = x
        break
data = f(feat.GetDefinition(), "AccessSelections")
data.AccessSelections(model, NULL)
data.CornerType = int(sys.argv[1])
data.GapDistance = float(sys.argv[2]) / 1000
data.OverlapUnderlapRatio = float(sys.argv[3])
data.OpenBendRegion = sys.argv[4] == "1"
print("modify:", feat.ModifyDefinition(data, model, NULL))
model.ForceRebuild3(True)
d = feat.GetDefinition()
print(feat.Name, "type", d.CornerType, "gap", d.GapDistance, "ratio", d.OverlapUnderlapRatio, "open", d.OpenBendRegion)
