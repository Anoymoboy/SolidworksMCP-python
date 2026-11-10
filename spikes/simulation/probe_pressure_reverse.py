"""Task 1.1 probe, part 3: reversing a pressure, and CWMaterial.GetPropertyByName.

Runs on the active part left by the earlier probes (study PRESSURE)."""

import json

import pythoncom
from win32com.client import VARIANT, dynamic

NULL = VARIANT(pythoncom.VT_DISPATCH, None)


def flag(o, *n):
    for x in n:
        try:
            o._FlagAsMethod(x)
        except Exception:
            pass
    return o


def oi():
    return VARIANT(pythoncom.VT_BYREF | pythoncom.VT_I4, -1)


def safe(f):
    try:
        return f()
    except Exception as e:
        return f"ERR {e}"


pythoncom.CoInitialize()
sw = dynamic.Dispatch(
    pythoncom.GetActiveObject("SldWorks.Application").QueryInterface(
        pythoncom.IID_IDispatch
    )
)
flag(sw, "GetAddInObject")
mgr = flag(
    sw.GetAddInObject("SldWorks.Simulation").CosmosWorks.ActiveDoc.StudyManager,
    "GetStudy",
)
st = next(
    flag(mgr.GetStudy(i), "RunAnalysis")
    for i in range(mgr.StudyCount)
    if mgr.GetStudy(i).Name == "PRESSURE"
)
lbc = flag(st.LoadsAndRestraintsManager, "GetLoadsAndRestraints")
p = next(
    o
    for o in (lbc.GetLoadsAndRestraints(i, oi()) for i in range(lbc.Count))
    if isinstance(safe(lambda o=o: o.PressureType), int)
)
flag(p, "PressureBeginEdit", "PressureEndEdit")
res = {}
p.PressureBeginEdit()
p.ReverseDirection = False
p.Value = -10e6
res["neg_endedit"] = p.PressureEndEdit()
res["neg_value_after"] = p.Value
res["run"] = st.RunAnalysis()
res["UX_negative_value"] = [
    round(float(x), 7)
    for x in flag(st.Results, "GetMinMaxDisplacement").GetMinMaxDisplacement(
        0, 1, NULL, 0, oi()
    )
]
p.PressureBeginEdit()
p.Value = 10e6
p.ReverseDirection2 = True
res["rev2_endedit"] = p.PressureEndEdit()
res["rev2_after"] = safe(lambda: p.ReverseDirection2)
res["run2"] = st.RunAnalysis()
res["UX_reverse2"] = [
    round(float(x), 7)
    for x in flag(st.Results, "GetMinMaxDisplacement").GetMinMaxDisplacement(
        0, 1, NULL, 0, oi()
    )
]
sb = flag(
    flag(st.SolidManager, "GetComponentAt").GetComponentAt(0, oi()), "GetSolidBodyAt"
).GetSolidBodyAt(0, oi())
mat = safe(
    lambda: flag(
        flag(sb, "GetDefaultMaterial").GetDefaultMaterial(), "GetPropertyByName"
    )
)
if not isinstance(mat, str):
    for name in ("EX", "SIGYLD"):
        b = VARIANT(pythoncom.VT_BYREF | pythoncom.VT_BOOL, False)
        res[f"prop_{name}"] = safe(lambda n=name, b=b: mat.GetPropertyByName(0, n, b))
else:
    res["material_obj"] = mat
print(json.dumps(res, indent=2, default=str))
