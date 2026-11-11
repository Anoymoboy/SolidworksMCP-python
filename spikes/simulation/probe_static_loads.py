"""Task 1.1 probe (add-static-simulation): the calls phase 0 did not verify.

Builds a 10 x 10 x 100 mm bar along +X (fixed at x = 0) and runs four
studies on it, recording what each returns:

- N_POS / N_NEG: a normal force of +1000 / -1000 N on the x = 100 face -
  which way does a normal force push?
- PLANE: 100 N along Top Plane's normal (RefDirType 2, Ucode 4,
  Comps [0, 0, F]) - a cantilever; which RefGeom object works, and the sign;
- PRESSURE: 10 MPa via AddPressure + Unit 3 (N/mm2) - same as 1000 N?

plus MeshState before/after meshing, ActiveStudy, GetLoadsAndRestraints
objects, GetDefaultMaterial, and GetMinMaxFactorOfSafety.

Run with SOLIDWORKS open:
    .venv\\Scripts\\python.exe -I spikes\\simulation\\probe_static_loads.py
"""

from __future__ import annotations

import json
import math
import re
import time
import traceback
from pathlib import Path

import pythoncom
from win32com.client import VARIANT, dynamic

TEMPLATE = r"C:\ProgramData\SOLIDWORKS\SOLIDWORKS 2025\templates\Part.PRTDOT"
MATLIB = r"C:\Program Files\SOLIDWORKS Corp\SOLIDWORKS\lang\english\sldmaterials\solidworks materials.sldmat"
SIM_DLL = r"C:\Program Files\SOLIDWORKS Corp\SOLIDWORKS\Simulation\cosworks.dll"
MATERIAL = "Plain Carbon Steel"
OUT = Path(__file__).with_name("probe_static_loads_result.json")
NULL = VARIANT(pythoncom.VT_DISPATCH, None)
report: dict = {}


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


def out_dbl():
    return VARIANT(pythoncom.VT_BYREF | pythoncom.VT_R8, 0.0)


def arr(items):
    return VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_VARIANT, list(items))


def dbl(items):
    return VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_R8, [float(x) for x in items])


def safe(fn):
    try:
        return fn()
    except Exception as exc:
        return f"ERR {type(exc).__name__}: {exc}"


def rec(key, value):
    report[key] = value
    print(f"{key}: {value}")


pythoncom.CoInitialize()
sw = dynamic.Dispatch(
    pythoncom.GetActiveObject("SldWorks.Application").QueryInterface(
        pythoncom.IID_IDispatch
    )
)
flag(sw, "GetAddInObject", "LoadAddIn", "NewDocument")
addin = sw.GetAddInObject("SldWorks.Simulation")
if addin is None:
    rec("LoadAddIn", sw.LoadAddIn(SIM_DLL))
    time.sleep(3)
    addin = sw.GetAddInObject("SldWorks.Simulation")
cw = addin.CosmosWorks

# ---- bar along +X
model = flag(
    sw.NewDocument(TEMPLATE, 0, 0, 0),
    "ClearSelection2",
    "ForceRebuild3",
    "GetBodies2",
    "FeatureByName",
)
ext = flag(model.Extension, "SelectByID2")
skm = flag(model.SketchManager, "InsertSketch", "CreateCenterRectangle")
fm = flag(model.FeatureManager, "FeatureExtrusion3")
ext.SelectByID2("Right Plane", "PLANE", 0, 0, 0, False, 0, NULL, 0)
skm.InsertSketch(True)
skm.CreateCenterRectangle(0, 0, 0, 0.005, 0.005, 0)
skm.InsertSketch(True)
fm.FeatureExtrusion3(
    True,
    False,
    False,
    0,
    0,
    0.1,
    0.0,
    False,
    False,
    False,
    False,
    0.0,
    0.0,
    False,
    False,
    False,
    False,
    True,
    False,
    True,
    0,
    0.0,
    False,
)
model.ClearSelection2(True)
model.ForceRebuild3(True)

body = flag(model.GetBodies2(0, False)[0], "GetFaces", "GetBodyBox")
box = list(body.GetBodyBox())
rec("bar_box_m", [round(v, 6) for v in box])
faces = [flag(f, "GetBox") for f in body.GetFaces()]
end0 = [
    f
    for f in faces
    if abs(f.GetBox()[0] - f.GetBox()[3]) < 1e-9 and abs(f.GetBox()[0] - box[0]) < 1e-6
][0]
end1 = [
    f
    for f in faces
    if abs(f.GetBox()[0] - f.GetBox()[3]) < 1e-9 and abs(f.GetBox()[0] - box[3]) < 1e-6
][0]

doc = cw.ActiveDoc
mgr = flag(doc.StudyManager, "CreateNewStudy3", "GetStudy")
rec("StudyCount_before", mgr.StudyCount)
rec("ActiveStudy_before", safe(lambda: mgr.ActiveStudy))


def new_study(name):
    err = out_int()
    st = mgr.CreateNewStudy3(name, 0, 0, err)
    flag(st, "RunAnalysis", "CreateMesh")
    sm = flag(st.SolidManager, "GetComponentAt")
    comp = flag(sm.GetComponentAt(0, out_int()), "GetSolidBodyAt")
    sb = flag(
        comp.GetSolidBodyAt(0, out_int()), "SetLibraryMaterial", "GetDefaultMaterial"
    )
    before = safe(
        lambda: flag(sb.GetDefaultMaterial(), "GetPropertyByName").MaterialName
    )
    ok = sb.SetLibraryMaterial(MATLIB, MATERIAL)
    after = safe(
        lambda: flag(sb.GetDefaultMaterial(), "GetPropertyByName").MaterialName
    )
    lbc = flag(
        st.LoadsAndRestraintsManager,
        "AddRestraint",
        "AddForce3",
        "AddPressure",
        "GetLoadsAndRestraints",
    )
    lbc.AddRestraint(0, arr([end0]), NULL, out_int())
    return (
        st,
        lbc,
        {
            "create_err": err.value,
            "material_before": before,
            "set_material": ok,
            "material_after": after,
            "ActiveStudy_after_create": safe(lambda: mgr.ActiveStudy),
        },
    )


def normal_force(lbc, value):
    e = out_int()
    f = lbc.AddForce3(
        1,
        0,
        -1,
        0,
        0,
        0,
        dbl([]),
        dbl([]),
        False,
        False,
        0,
        0,
        0,
        value,
        dbl([1.0] * 6),
        False,
        False,
        arr([end1]),
        NULL,
        False,
        e,
    )
    return f, e.value


def mesh_run_results(st, info):
    mesh = flag(st.Mesh, "GetDefaultElementSizeAndTolerance")
    info["MeshState_before"] = safe(lambda: mesh.MeshState)
    mesh.Quality = 1
    el, tl = out_dbl(), out_dbl()
    mesh.GetDefaultElementSizeAndTolerance(0, el, tl)
    info["mesh_rc"] = st.CreateMesh(0, el.value, tl.value)
    info["MeshState_after"] = safe(lambda: mesh.MeshState)
    info["nodes"] = safe(lambda: mesh.NodeCount)
    info["elements"] = safe(lambda: mesh.ElementCount)
    info["Results_before_run_is_none"] = safe(lambda: st.Results is None)
    t0 = time.time()
    info["run_rc"] = st.RunAnalysis()
    info["solve_s"] = round(time.time() - t0, 2)
    res = flag(
        st.Results,
        "GetMinMaxDisplacement",
        "GetMinMaxStress",
        "GetMinMaxFactorOfSafety",
    )
    for comp, name in ((0, "UX"), (1, "UY"), (2, "UZ"), (3, "URES")):
        v = safe(
            lambda c=comp: [
                round(float(x), 7)
                for x in res.GetMinMaxDisplacement(c, 1, NULL, 0, out_int())
            ]
        )
        info[name] = v
    info["VON_MPa"] = safe(
        lambda: [
            round(float(x), 4) for x in res.GetMinMaxStress(9, 0, 1, NULL, 3, out_int())
        ]
    )
    for crit in (4, 0):
        e = out_int()
        info[f"FOS_crit{crit}"] = safe(
            lambda c=crit, e=e: (
                list(res.GetMinMaxFactorOfSafety(True, arr([]), c, 1, e)),
                e.value,
            )
        )
    return info


def lbc_objects(lbc):
    out = []
    for i in range(lbc.Count):
        o = lbc.GetLoadsAndRestraints(i, out_int())
        out.append(
            {
                "index": i,
                "RestraintType": safe(lambda: o.RestraintType),
                "ForceType": safe(lambda: o.ForceType),
                "PressureType": safe(lambda: o.PressureType),
            }
        )
    return out


studies = {}
try:
    st, lbc, info = new_study("N_POS")
    f, e = normal_force(lbc, 1000.0)
    info["force_err"] = e
    info["lbc"] = lbc_objects(lbc)
    studies["N_POS"] = mesh_run_results(st, info)

    st, lbc, info = new_study("N_NEG")
    f, e = normal_force(lbc, -1000.0)
    info["force_err"] = e
    studies["N_NEG"] = mesh_run_results(st, info)

    st, lbc, info = new_study("PLANE")
    feat = model.FeatureByName("Top Plane")
    candidates = {
        "feature": feat,
        "refplane": safe(
            lambda: flag(feat, "GetSpecificFeature2").GetSpecificFeature2()
        ),
    }
    for label, ref in candidates.items():
        if isinstance(ref, str):
            info[f"plane_{label}"] = ref
            continue
        e = out_int()
        force = safe(
            lambda r=ref, e=e: lbc.AddForce3(
                0,
                0,
                2,
                0,
                0,
                0,
                dbl([]),
                dbl([]),
                False,
                False,
                0,
                0,
                4,
                0.0,
                dbl([0.0, 0.0, 100.0]),
                False,
                False,
                arr([end1]),
                VARIANT(pythoncom.VT_DISPATCH, r),
                False,
                e,
            )
        )
        info[f"plane_{label}"] = {
            "force_none": force is None if not isinstance(force, str) else force,
            "err": e.value,
        }
        if not isinstance(force, str) and force is not None:
            info["plane_ref_used"] = label
            break
    studies["PLANE"] = mesh_run_results(st, info)

    st, lbc, info = new_study("PRESSURE")
    e = out_int()
    p = lbc.AddPressure(0, arr([end1]), NULL, e)
    info["pressure_err"] = e.value
    flag(p, "PressureBeginEdit", "PressureEndEdit")
    info["pressure_unit_before"] = safe(lambda: p.Unit)
    p.PressureBeginEdit()
    p.Unit = 3
    p.Value = 10.0
    info["pressure_endedit"] = p.PressureEndEdit()
    info["pressure_unit_after"] = safe(lambda: p.Unit)
    info["pressure_value_after"] = safe(lambda: p.Value)
    info["pressure_reverse"] = safe(lambda: p.ReverseDirection)
    studies["PRESSURE"] = mesh_run_results(st, info)

    rec("StudyCount_after", mgr.StudyCount)
    rec("ActiveStudy_after", safe(lambda: mgr.ActiveStudy))
    rec(
        "names", [safe(lambda i=i: mgr.GetStudy(i).Name) for i in range(mgr.StudyCount)]
    )
    mgr.ActiveStudy = 0
    rec("ActiveStudy_set_0", safe(lambda: mgr.ActiveStudy))
except Exception:
    report["error"] = traceback.format_exc()
    print(report["error"])

report["studies"] = studies
E, A, L, I = 210e9, 1e-4, 0.1, (0.01**4) / 12
report["hand"] = {
    "axial_mm": 1000 * L / (E * A) * 1000,
    "cantilever_mm": 100 * L**3 / (3 * E * I) * 1000,
}
for k, v in studies.items():
    print(k, json.dumps(v))
print("hand", report["hand"])
OUT.write_text(json.dumps(report, indent=2, default=str), encoding="utf-8")
