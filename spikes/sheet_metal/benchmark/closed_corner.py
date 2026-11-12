"""Close the four corners of the active sheet metal box.

Selects the end faces of the front (z>0) and rear (z<0) flanges, so those
flanges overlap the side flanges, then sets type/gap/ratio/open bend.
Usage: python closed_corner.py [list|apply] gap_mm
"""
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
model = __import__("docpick").pick(sw)
f(model, "GetBodies2", "ClearSelection2", "InsertSheetMetalClosedCorner",
  "FeatureByPositionReverse", "ForceRebuild3", "GetTitle")
print("doc:", model.GetTitle())
body = f(model.GetBodies2(0, True)[0], "GetFaces")

cands = []
for face in body.GetFaces():
    f(face, "GetBox", "GetArea")
    try:
        n = [round(v, 3) for v in face.Normal]
    except Exception:
        continue
    box = [round(v * 1000, 3) for v in face.GetBox()]
    area = face.GetArea() * 1e6
    # end faces of front/rear flanges: normal +-X, sitting at |z| ~ 99..100, tall
    if abs(abs(n[2]) - 1) < 1e-6 and min(abs(box[0]), abs(box[3])) > 94 and box[4] - box[1] > 30 and area < 500:
        cands.append((face, n, box, round(area, 2)))

for _, n, box, a in cands:
    print("cand normal", n, "box", box, "area", a)

if sys.argv[1:2] == ["apply"]:
    gap = float(sys.argv[2])
    model.ClearSelection2(True)
    pick = cands[: int(sys.argv[3])] if len(sys.argv) > 3 else cands
    for face, *_ in pick:
        f(face, "Select4")
        print("select", face.Select4(True, NULL))
    smgr = f(model.SelectionManager, "GetSelectedObjectCount2")
    print("selected count", smgr.GetSelectedObjectCount2(-1))
    print("insert ret", model.InsertSheetMetalClosedCorner())
    feat = None
    for i in range(6):
        x = f(model.FeatureByPositionReverse(i), "GetTypeName2", "GetDefinition", "ModifyDefinition")
        if x is not None:
            print("  feat", i, x.Name, x.GetTypeName2())
        if x is not None and x.GetTypeName2() == "CornerFeat":
            feat = x
            break
    print("feature:", feat and feat.Name)
    data = f(feat.GetDefinition(), "AccessSelections", "ReleaseSelectionAccess")
    print("before:", data.CornerType, data.GapDistance, data.OverlapUnderlapRatio, data.OpenBendRegion)
    data.AccessSelections(model, NULL)
    data.CornerType = 2
    data.GapDistance = gap / 1000
    data.OverlapUnderlapRatio = 1.0
    data.OpenBendRegion = True
    print("modify:", feat.ModifyDefinition(data, model, NULL))
    model.ForceRebuild3(True)
    d2 = feat.GetDefinition()
    print("after:", d2.CornerType, d2.GapDistance, d2.OverlapUnderlapRatio, d2.OpenBendRegion)
