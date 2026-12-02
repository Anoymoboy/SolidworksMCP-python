r"""Probe a solved beam/truss study (read-only): beams, joints, LBC entities.

Run while SOLIDWORKS has the beam part active:
    .venv\Scripts\python.exe -I spikes\simulation\probe_beam_study.py [study]
"""

import sys

import pythoncom
import win32com.client as wc
from win32com.client import VARIANT, dynamic

pythoncom.CoInitialize()
app = dynamic.Dispatch(pythoncom.GetActiveObject("SldWorks.Application").QueryInterface(pythoncom.IID_IDispatch))
app._FlagAsMethod("GetAddInObject")
cw = app.GetAddInObject("SldWorks.Simulation").CosmosWorks
doc = cw.ActiveDoc
mgr = doc.StudyManager
mgr._FlagAsMethod("GetStudy")


def out():
    return VARIANT(pythoncom.VT_BYREF | pythoncom.VT_I4, -1)


def tname(o):
    try:
        return o._oleobj_.GetTypeInfo().GetDocumentation(-1)[0]
    except Exception as exc:  # noqa: BLE001
        return f"? {exc}"


BEAM_PROPS = (
    "BeamType", "BeamShearY", "BeamShearZ", "BeamTorsionalConstant",
    "BeamTorsionalConstantUnit", "BeamDistForMaxShearStress",
    "BeamEnd1ConnectionType", "BeamEnd2ConnectionType",
)


def get(o, n):
    try:
        return getattr(o, n)
    except Exception as exc:  # noqa: BLE001
        return f"X {exc}"


def has(o, n):
    try:
        o._oleobj_.GetIDsOfNames(n)
        return True
    except Exception:  # noqa: BLE001
        return False


want = sys.argv[1] if len(sys.argv) > 1 else None
for i in range(mgr.StudyCount):
    st = mgr.GetStudy(i)
    if want and st.Name != want:
        continue
    print("STUDY", i, st.Name, "type", st.AnalysisType, "meshtype", st.Mesh.MeshType)
    bm = st.BeamManager
    for n in ("GetBeamBodyAt", "GetJointGroup"):
        bm._FlagAsMethod(n)
    print(" beams", bm.BeamCount)
    for j in range(bm.BeamCount):
        b = bm.GetBeamBodyAt(j, out())
        print("   raw", repr(b), tname(b))
        if isinstance(b, tuple):
            b = b[0]
        print("   beam", j, {n: get(b, n) for n in BEAM_PROPS})
    sm = st.SolidManager
    sm._FlagAsMethod("GetComponentAt")
    for c in range(sm.ComponentCount):
        comp = sm.GetComponentAt(c, out())
        comp._FlagAsMethod("GetSolidBodyAt")
        for k in range(comp.SolidBodyCount):
            print("  solid", k, tname(comp.GetSolidBodyAt(k, out())))
    lbc = st.LoadsAndRestraintsManager
    lbc._FlagAsMethod("GetLoadsAndRestraints")
    for k in range(lbc.Count):
        item = lbc.GetLoadsAndRestraints(k, out())
        item._FlagAsMethod("GetEntityAt")
        print(" LBC", get(item, "Name"), "Type", get(item, "Type"), "n", get(item, "EntityCount"))
        for e in range(int(get(item, "EntityCount") or 0)):
            ent = item.GetEntityAt(e, out())
            print("    ent", repr(ent), [n for n in ("GetCurveParams3", "GetPoint", "GetFaceCount", "GetArea", "GetCurve", "IsSafe", "GetBodies2", "GetType", "GetFaces") if has(ent, n)])
