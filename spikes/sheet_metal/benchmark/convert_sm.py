"""Convert B_2 to sheet metal by entity selection.

python convert_sm.py <reverse 0/1> <face_mark> <bend_mark> <rip_mark|none> [dry]
Faces are identified by their normal (rounded), as listed for B_2.
"""
import sys

import pythoncom
import win32com.client as w
from win32com.client import dynamic

import docpick
from solidworks_mcp.adapters import sw_type_info as sti


def f(o, *n):
    if o is not None:
        sti.flag_members(o, *n)
    return o


IN = 0.0254
pythoncom.CoInitialize()
sw = dynamic.Dispatch(pythoncom.GetActiveObject("SldWorks.Application").QueryInterface(pythoncom.IID_IDispatch))
m = f(docpick.pick(sw), "ClearSelection2", "ForceRebuild3", "GetBodies2", "FeatureByPositionReverse")
reverse = sys.argv[1] == "1"
face_mark, bend_mark = int(sys.argv[2]), int(sys.argv[3])
rip_mark = None if sys.argv[4] == "none" else int(sys.argv[4])
dry = "dry" in sys.argv

NORMALS = {
    "F0": (0, -1, 0), "F1": (0.928, 0.371, 0), "F2": (0, 1, 0), "F3": (0, 0, -1),
    "F4": (0, -0.707, 0.707), "F5": (0, 0.707, 0.707), "F6": (0.804, 0.322, 0.5),
    "F7": (-0.928, 0.371, 0), "F8": (-0.804, 0.322, 0.5),
}
BENDS = [("F2", "F3"), ("F2", "F5"), ("F2", "F1"), ("F2", "F7"), ("F5", "F4"), ("F1", "F6"), ("F7", "F8")]
RIPS = [("F1", "F3"), ("F3", "F7"), ("F1", "F5"), ("F5", "F7"), ("F5", "F6"), ("F5", "F8"), ("F4", "F6"), ("F4", "F8")]

body = f(m.GetBodies2(0, True)[0], "GetFaces", "GetEdges")


def name_of(face):
    n = tuple(round(v, 3) for v in face.Normal)
    for k, v in NORMALS.items():
        if all(abs(a - b) < 2e-3 for a, b in zip(n, v)):
            return k
    return None


faces = {name_of(fc): fc for fc in body.GetFaces()}
edges = {}
for e in body.GetEdges():
    f(e, "GetTwoAdjacentFaces2")
    a, b = e.GetTwoAdjacentFaces2()
    edges[frozenset((name_of(a), name_of(b)))] = e

smgr = f(m.SelectionManager, "CreateSelectData")
m.ClearSelection2(True)


def pick(entity, mark, append):
    sd = smgr.CreateSelectData()
    sd.Mark = mark
    return f(entity, "Select4").Select4(append, sd)


ok = [pick(faces["F2"], face_mark, False)]
ok += [pick(edges[frozenset(p)], bend_mark, True) for p in BENDS]
if rip_mark is not None:
    ok += [pick(edges[frozenset(p)], rip_mark, True) for p in RIPS]
print("selections:", ok)
if dry:
    raise SystemExit
fm = f(m.FeatureManager, "InsertConvertToSheetMetal2")
res = fm.InsertConvertToSheetMetal2(0.125 * IN, reverse, False, 0.225 * IN, 0.08 * IN, 3, 0.5, int(__import__("os").environ.get("OVL", "1")), 0.5, False)
print("convert:", res)
m.ForceRebuild3(False)
for i in range(4):
    x = f(m.FeatureByPositionReverse(i), "GetTypeName2")
    print("  ", x.Name, x.GetTypeName2())
for bd in m.GetBodies2(0, True) or ():
    f(bd, "GetBodyBox", "GetFaceCount")
    print("  box in", [round(v / IN, 4) for v in bd.GetBodyBox()], "faces", bd.GetFaceCount())
