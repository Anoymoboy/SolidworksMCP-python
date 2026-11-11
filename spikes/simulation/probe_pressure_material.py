"""Task 1.1 probe, part 2: pressure in Pa, and reading a study's material.

Runs on the active part left by probe_static_loads.py (a bar with studies
N_POS, N_NEG, PLANE, PRESSURE). Checks:

- PRESSURE with Unit left at Pa (0) and Value = 10e6 (10 MPa): does it match
  the 1000 N normal force? Then ReverseDirection = True: does it flip?
- where the study's material name can be read: CWMaterial.Source /
  GetPropertyByName, the part's own material, and a study created after the
  part has a material.
"""

from __future__ import annotations

import json
import time
from pathlib import Path

import pythoncom
from win32com.client import VARIANT, dynamic

NULL = VARIANT(pythoncom.VT_DISPATCH, None)


def flag(obj, *names):
    if obj is not None:
        for n in names:
            try:
                obj._FlagAsMethod(n)
            except Exception:
                pass
    return obj


def out_int():
    return VARIANT(pythoncom.VT_BYREF | pythoncom.VT_I4, -1)


def safe(fn):
    try:
        return fn()
    except Exception as exc:
        return f"ERR {type(exc).__name__}: {exc}"


pythoncom.CoInitialize()
sw = dynamic.Dispatch(
    pythoncom.GetActiveObject("SldWorks.Application").QueryInterface(
        pythoncom.IID_IDispatch
    )
)
flag(sw, "GetAddInObject")
cw = sw.GetAddInObject("SldWorks.Simulation").CosmosWorks
model = flag(sw.ActiveDoc, "GetMaterialPropertyName2", "SetMaterialPropertyName2")
mgr = flag(cw.ActiveDoc.StudyManager, "GetStudy", "CreateNewStudy3")
res: dict = {}


def study(name):
    for i in range(mgr.StudyCount):
        s = mgr.GetStudy(i)
        if s.Name == name:
            return flag(s, "RunAnalysis", "CreateMesh")
    raise LookupError(name)


def ux(st):
    r = flag(st.Results, "GetMinMaxDisplacement")
    return [
        round(float(x), 7) for x in r.GetMinMaxDisplacement(0, 1, NULL, 0, out_int())
    ]


st = study("PRESSURE")
lbc = flag(st.LoadsAndRestraintsManager, "GetLoadsAndRestraints")
for i in range(lbc.Count):
    obj = lbc.GetLoadsAndRestraints(i, out_int())
    if isinstance(safe(lambda o=obj: o.PressureType), int):
        p = flag(obj, "PressureBeginEdit", "PressureEndEdit")
        break
res["pressure_type"] = p.PressureType
p.PressureBeginEdit()
p.Value = 10e6
res["endedit_pa"] = p.PressureEndEdit()
res["unit_value_after"] = (p.Unit, p.Value)
res["run_pa"] = st.RunAnalysis()
res["UX_10MPa_as_Pa"] = ux(st)
p.PressureBeginEdit()
p.ReverseDirection = True
res["endedit_reverse"] = p.PressureEndEdit()
res["reverse_after"] = safe(lambda: p.ReverseDirection)
res["run_reverse"] = st.RunAnalysis()
res["UX_reversed"] = ux(st)
# also: does Unit stick when set before BeginEdit?
p.Unit = 3
res["unit_set_outside_edit"] = p.Unit

# material: what the API can tell us
print(json.dumps(res, indent=2, default=str), flush=True)
sm = flag(st.SolidManager, "GetComponentAt")
sb = flag(
    flag(sm.GetComponentAt(0, out_int()), "GetSolidBodyAt").GetSolidBodyAt(
        0, out_int()
    ),
    "GetDefaultMaterial",
)
mat = safe(lambda: flag(sb.GetDefaultMaterial(), "GetPropertyByName"))
res["cw_material"] = (
    {}
    if isinstance(mat, str)
    else {
        "MaterialName": safe(lambda: mat.MaterialName),
        "Source": safe(lambda: mat.Source),
        "EX_SI": safe(lambda: mat.GetPropertyByName(0, "EX", out_int())),
        "SIGYLD_SI": safe(lambda: mat.GetPropertyByName(0, "SIGYLD", out_int())),
    }
)
res["part_material_before"] = safe(
    lambda: model.GetMaterialPropertyName2("", pythoncom.Missing)
)
db = VARIANT(pythoncom.VT_BYREF | pythoncom.VT_BSTR, "")
res["part_material_before_byref"] = safe(
    lambda: (model.GetMaterialPropertyName2("", db), db.value)
)
model.SetMaterialPropertyName2("", "SOLIDWORKS Materials", "AISI 1020")
db2 = VARIANT(pythoncom.VT_BYREF | pythoncom.VT_BSTR, "")
res["part_material_after"] = safe(
    lambda: (model.GetMaterialPropertyName2("", db2), db2.value)
)
new = flag(mgr.CreateNewStudy3("FROM_PART", 0, 0, out_int()), "RunAnalysis")
nsb = flag(
    flag(new.SolidManager, "GetComponentAt").GetComponentAt(0, out_int()),
    "GetSolidBodyAt",
).GetSolidBodyAt(0, out_int())
nmat = safe(
    lambda: flag(
        flag(nsb, "GetDefaultMaterial").GetDefaultMaterial(), "GetPropertyByName"
    )
)
res["new_study_material_obj"] = nmat if isinstance(nmat, str) else "ok"
res["new_study_material"] = (
    {}
    if isinstance(nmat, str)
    else {
        "MaterialName": safe(lambda: nmat.MaterialName),
        "Source": safe(lambda: nmat.Source),
        "EX_SI": safe(lambda: nmat.GetPropertyByName(0, "EX", out_int())),
    }
)
print(json.dumps(res, indent=2, default=str))
Path(__file__).with_name("probe_pressure_material_result.json").write_text(
    json.dumps(res, indent=2, default=str), encoding="utf-8"
)
