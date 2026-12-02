r"""Spike: build a beam/truss study through the API on the active part.

Throwaway. Run while SOLIDWORKS has Beam frame 2 active:
    .venv\Scripts\python.exe -I spikes\simulation\spike_beam_study.py
"""

import sys

import pythoncom
from win32com.client import VARIANT, dynamic

pythoncom.CoInitialize()
NULL = VARIANT(pythoncom.VT_DISPATCH, None)


def out():
    return VARIANT(pythoncom.VT_BYREF | pythoncom.VT_I4, -1)


def arr(items):
    return VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_VARIANT, items)


def dbl(items):
    return VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_R8, items)


def fl(o, *names):
    for n in names:
        o._FlagAsMethod(n)
    return o


app = fl(dynamic.Dispatch(pythoncom.GetActiveObject("SldWorks.Application").QueryInterface(pythoncom.IID_IDispatch)), "GetAddInObject")
model = app.ActiveDoc
fl(model, "ForceRebuild3", "ClearSelection2", "FeatureByName")
ext = fl(model.Extension, "SelectByID2")
sel = fl(model.SelectionManager, "GetSelectedObject6")
cw = app.GetAddInObject("SldWorks.Simulation").CosmosWorks
mgr = fl(cw.ActiveDoc.StudyManager, "GetStudy", "CreateNewStudy3", "DeleteStudy")
NAME = sys.argv[1] if len(sys.argv) > 1 else "Spike Beam"
for i in range(mgr.StudyCount):
    if mgr.GetStudy(i).Name == NAME:
        mgr.DeleteStudy(NAME)
        break
err = out()
st = fl(mgr.CreateNewStudy3(NAME, 0, 0, err), "RunAnalysis", "CreateMesh")
print("create err", err.value)
mgr.ActiveStudy = mgr.StudyCount - 1

sm = fl(st.SolidManager, "GetComponentAt")
comp = fl(sm.GetComponentAt(0, out()), "GetSolidBodyAt")
bm = fl(st.BeamManager, "GetBeamBodyAt", "GetJointGroup")
for k in range(comp.SolidBodyCount):
    body = fl(comp.GetSolidBodyAt(k, out()), "ConvertToBeamBody")
    try:
        print("solid name", body.SolidBodyName)
    except Exception as exc:  # noqa: BLE001
        print("solid name X", exc)
    print("convert", k, body.ConvertToBeamBody())
    print("  beams now", bm.BeamCount, [round(bm.GetBeamBodyAt(j, out()).BeamTorsionalConstant * 1e12) for j in range(bm.BeamCount)])
    print("  solids left", comp.SolidBodyCount)


def pick(kind, x, y, z):
    model.ClearSelection2(True)
    ok = ext.SelectByID2("", kind, x / 1000, y / 1000, z / 1000, False, 0, NULL, 0)
    return sel.GetSelectedObject6(1, -1) if ok else None


for j in range(bm.BeamCount):
    b = bm.GetBeamBodyAt(j, out())
    print(" beam", j, "type", b.BeamType, "J", b.BeamTorsionalConstant, "sy", b.BeamShearY)
joints = fl(bm.GetJointGroup(out()), "JointsBeginEdit", "JointsEndEdit", "CalculateJoints")
joints.JointsBeginEdit()
joints.IncludeAllSelectedBeam = True
joints.CalculateJoints()
print("joints end", joints.JointsEndEdit())

lbc = fl(st.LoadsAndRestraintsManager, "AddRestraint", "AddForce3", "AddGravity", "GetLoadsAndRestraints")
TRY = {
    "A cable end face": ("FACE", 0, 2000, 0),
    "B beam end face": ("FACE", 0, 0, 0),
    "A vertex/edge": ("EDGE", 0, 2006, 0),
}
for label, (kind, x, y, z) in TRY.items():
    ent = pick(kind, x, y, z)
    print(label, "picked", ent is not None)
    if ent is None:
        continue
    e = out()
    r = lbc.AddRestraint(0, arr([ent]), NULL, e)
    print("  AddRestraint ->", r is not None, "err", e.value)
print("lbc count", lbc.Count)
