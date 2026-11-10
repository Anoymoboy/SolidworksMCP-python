"""Phase 0 spike: can pywin32 drive SOLIDWORKS Simulation end to end?

Builds a 10 x 10 x 100 mm steel bar, fixes one end face, applies a 1000 N
normal force on the other end face, meshes (default size, high quality),
runs a static study and compares the max displacement / stress with the
hand calculation (delta = F L / (E A), sigma = F / A).

Throwaway script: run with the dev venv's python. Logs every step so a
failure shows exactly which API call (or which marshalling) broke.
"""

from __future__ import annotations

import json
import re
import sys
import time
import traceback
from pathlib import Path

import pythoncom
import win32com.client
from win32com.client import VARIANT, dynamic

TEMPLATE = r"C:\ProgramData\SOLIDWORKS\SOLIDWORKS 2025\templates\Part.PRTDOT"
MATLIB = r"C:\Program Files\SOLIDWORKS Corp\SOLIDWORKS\lang\english\sldmaterials\solidworks materials.sldmat"
MATERIAL = "Plain Carbon Steel"
SIM_DLL = r"C:\Program Files\SOLIDWORKS Corp\SOLIDWORKS\Simulation\cosworks.dll"

SIDE_MM = 10.0
LENGTH_MM = 100.0
FORCE_N = 1000.0

OUT = Path(__file__).with_name("spike_result.json")
log: list[dict] = []


def step(name, fn):
    t0 = time.time()
    try:
        value = fn()
        err = globals().get("ERR")
        rec = {
            "step": name,
            "ok": True,
            "secs": round(time.time() - t0, 2),
            "value": repr(value)[:300],
            "err_out": (err.value if err is not None else None),
        }
        if err is not None:
            value_err = err.value
            err.value = 0
            rec["value"] += f"  [ErrorCode out={value_err}]"
        print(f"[ OK ] {name} ({rec['secs']}s): {rec['value']}")
        log.append(rec)
        time.sleep(0.5)  # settle pause, as the adapter does
        return value
    except Exception as exc:  # spike: record and stop
        rec = {
            "step": name,
            "ok": False,
            "error": f"{type(exc).__name__}: {exc}",
            "trace": traceback.format_exc(),
        }
        print(f"[FAIL] {name}: {rec['error']}")
        log.append(rec)
        dump()
        sys.exit(1)


def dump(extra: dict | None = None):
    OUT.write_text(
        json.dumps({"log": log, **(extra or {})}, indent=2), encoding="utf-8"
    )


def flag(obj, *names):
    obj._FlagAsMethod(*names)
    return obj


def dispatch_array(items):
    return VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_VARIANT, list(items))


def double_array(items):
    return VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_R8, list(items))


NULL_DISPATCH = VARIANT(pythoncom.VT_DISPATCH, None)


def out_int():
    return VARIANT(pythoncom.VT_BYREF | pythoncom.VT_I4, 0)


def out_double():
    return VARIANT(pythoncom.VT_BYREF | pythoncom.VT_R8, 0.0)


def unpack(result):
    """Late-bound calls with ByRef outs return (value, out1, ...)."""
    if isinstance(result, tuple):
        return result[0], list(result[1:])
    return result, []


def material_modulus_pa() -> float:
    raw = Path(MATLIB).read_bytes()
    bom = raw[:2] in (bytes([0xFF, 0xFE]), bytes([0xFE, 0xFF]))
    xml = raw.decode("utf-16" if bom else "utf-8", errors="replace")
    block = re.search(
        r'<material name="%s".*?</material>' % re.escape(MATERIAL), xml, re.S
    )
    ex = re.search(r'<EX\b[^>]*value="([^"]+)"', block.group(0))
    return float(ex.group(1))


# ---------------------------------------------------------------- connect
pythoncom.CoInitialize()
sw = step(
    "attach to running SolidWorks",
    lambda: dynamic.Dispatch(
        pythoncom.GetActiveObject("SldWorks.Application").QueryInterface(
            pythoncom.IID_IDispatch
        )
    ),
)
flag(sw, "GetAddInObject", "LoadAddIn", "NewDocument", "ActiveDoc", "RevisionNumber")
step("SolidWorks revision", lambda: sw.RevisionNumber())


def get_sim():
    addin = sw.GetAddInObject("SldWorks.Simulation")
    if addin is None:
        status = sw.LoadAddIn(SIM_DLL)
        print(f"       LoadAddIn status: {status}")
        time.sleep(3)
        addin = sw.GetAddInObject("SldWorks.Simulation")
    if addin is None:
        raise RuntimeError(
            "Simulation add-in object unavailable (not loaded or not licensed)"
        )
    return addin


addin = step("get Simulation add-in", get_sim)
cw = step("CosmosWorks object", lambda: addin.CosmosWorks)

# ---------------------------------------------------------------- build bar
model = step("new part", lambda: sw.NewDocument(TEMPLATE, 0, 0, 0))
flag(model, "ClearSelection2", "ForceRebuild3", "GetTitle")
ext = model.Extension
flag(ext, "SelectByID2")
skm = model.SketchManager
flag(skm, "InsertSketch", "CreateCenterRectangle")
fm = model.FeatureManager
flag(fm, "FeatureExtrusion3")

step(
    "select Right Plane",
    lambda: ext.SelectByID2(
        "Right Plane", "PLANE", 0, 0, 0, False, 0, NULL_DISPATCH, 0
    ),
)
step("open sketch", lambda: skm.InsertSketch(True))
h = SIDE_MM / 2000.0
step("center rectangle 10x10", lambda: skm.CreateCenterRectangle(0, 0, 0, h, h, 0))
step("close sketch", lambda: skm.InsertSketch(True))
step(
    "extrude 100 mm",
    lambda: fm.FeatureExtrusion3(
        True,
        False,
        False,
        0,
        0,
        LENGTH_MM / 1000.0,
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
    ),
)
model.ClearSelection2(True)
step("rebuild", lambda: model.ForceRebuild3(True))

# ---------------------------------------------------------------- faces by geometry
part = model  # IPartDoc methods on the same dispatch
flag(part, "GetBodies2")


def find_end_faces():
    bodies = part.GetBodies2(0, False)
    body = flag(bodies[0], "GetFaces", "GetBodyBox")
    box = body.GetBodyBox()
    faces = body.GetFaces()
    info = []
    for f in faces:
        flag(f, "GetBox", "GetSurface", "GetArea")
        fb = f.GetBox()
        info.append((f, fb, f.GetArea()))
    # end faces: planar faces whose x-extent is ~0 at the body's min / max x
    xmin, xmax = box[0], box[3]
    fixed = [
        f for f, fb, _ in info if abs(fb[0] - fb[3]) < 1e-9 and abs(fb[0] - xmin) < 1e-6
    ]
    loaded = [
        f for f, fb, _ in info if abs(fb[0] - fb[3]) < 1e-9 and abs(fb[0] - xmax) < 1e-6
    ]
    areas = {
        "fixed_mm2": [a * 1e6 for f, _, a in info if f in fixed],
        "loaded_mm2": [a * 1e6 for f, _, a in info if f in loaded],
    }
    if len(fixed) != 1 or len(loaded) != 1:
        raise RuntimeError(
            f"expected one face at each end, got {len(fixed)} / {len(loaded)}; body box {box}"
        )
    return (
        fixed[0],
        loaded[0],
        {"body_box_m": list(box), "face_count": len(info), **areas},
    )


fixed_face, load_face, face_info = step("find end faces by geometry", find_end_faces)

# ---------------------------------------------------------------- study
ERR, EL, TL = out_int(), out_double(), out_double()
doc = step("Simulation ActiveDoc", lambda: cw.ActiveDoc)
mgr = doc.StudyManager
flag(mgr, "CreateNewStudy3", "GetStudy")
study, outs = unpack(
    step(
        "CreateNewStudy3 (static, solid)",
        lambda: mgr.CreateNewStudy3("Spike_Static", 0, 0, ERR),
    )
)
if study is None:
    step(
        "study object present",
        lambda: (_ for _ in ()).throw(
            RuntimeError(f"CreateNewStudy3 returned None, outs={outs}")
        ),
    )
flag(study, "RunAnalysis", "CreateMesh")

solid_mgr = flag(study.SolidManager, "GetComponentAt")
comp, _ = unpack(step("GetComponentAt(0)", lambda: solid_mgr.GetComponentAt(0, ERR)))
flag(comp, "GetSolidBodyAt")
sbody, _ = unpack(step("GetSolidBodyAt(0)", lambda: comp.GetSolidBodyAt(0, ERR)))
flag(sbody, "SetLibraryMaterial", "GetDefaultMaterial")
step(
    f"SetLibraryMaterial({MATERIAL})",
    lambda: sbody.SetLibraryMaterial(MATLIB, MATERIAL),
)

lbc = flag(study.LoadsAndRestraintsManager, "AddRestraint", "AddForce3")
res, outs = unpack(
    step(
        "AddRestraint fixed on end face",
        lambda: lbc.AddRestraint(0, dispatch_array([fixed_face]), NULL_DISPATCH, ERR),
    )
)
step(
    "restraint object present",
    lambda: (
        (res is not None)
        or (_ for _ in ()).throw(RuntimeError(f"no restraint, outs={outs}"))
    ),
)

force, outs = unpack(
    step(
        "AddForce3 normal 1000 N on end face",
        lambda: lbc.AddForce3(
            1,  # ForceType: swsForceTypeNormal
            0,  # SelectionType: face/edge/vertex
            -1,  # RefDirType: none
            0,
            0,
            0,  # interpolation / dist option / rows (unused)
            double_array([]),  # DistValue
            double_array([]),  # ForceValue
            False,
            False,
            0,
            0,  # nonuniform flags (uniform)
            0,  # Ucode: 0 for normal force
            FORCE_N,  # TorqueNFVal: the normal force
            double_array([1.0] * 6),  # Comps per Remarks for normal force
            False,
            False,
            dispatch_array([load_face]),
            NULL_DISPATCH,
            False,
            ERR,
        ),
    )
)
step(
    "force object present",
    lambda: (
        (force is not None)
        or (_ for _ in ()).throw(RuntimeError(f"no force, outs={outs}"))
    ),
)

mesh = study.Mesh
flag(mesh, "GetDefaultElementSizeAndTolerance")
mesh.Quality = 1  # high
el_tol = step(
    "default element size/tolerance (mm)",
    lambda: (mesh.GetDefaultElementSizeAndTolerance(0, EL, TL), EL.value, TL.value),
)
el, tl = EL.value, TL.value
step("CreateMesh", lambda: study.CreateMesh(0, el, tl))
step("RunAnalysis", lambda: study.RunAnalysis())

results = flag(study.Results, "GetMinMaxDisplacement", "GetMinMaxStress")
# The (min node, min, max node, max) tuple is the value itself - not unpacked.
ures = step(
    "max resultant displacement (mm)",
    lambda: results.GetMinMaxDisplacement(3, 1, NULL_DISPATCH, 0, ERR),
)
vm = step(
    "von Mises min/max (N/mm2)",
    lambda: results.GetMinMaxStress(9, 0, 1, NULL_DISPATCH, 3, ERR),
)

# ---------------------------------------------------------------- hand check
E = material_modulus_pa()
A = (SIDE_MM / 1000.0) ** 2
delta_mm = FORCE_N * (LENGTH_MM / 1000.0) / (E * A) * 1000.0
sigma_mpa = FORCE_N / A / 1e6
fea_delta = float(ures[3])
fea_vm_max = float(vm[3])
summary = {
    "E_Pa": E,
    "mesh_element_size_mm": el,
    "mesh_tolerance_mm": tl,
    "faces": face_info,
    "hand_delta_mm": delta_mm,
    "fea_max_URES_mm": fea_delta,
    "delta_diff_pct": (fea_delta - delta_mm) / delta_mm * 100,
    "hand_sigma_MPa": sigma_mpa,
    "fea_vm_min_max_MPa": [float(vm[1]), fea_vm_max],
    "raw_ures": [float(x) for x in ures],
}
print(json.dumps(summary, indent=2))
dump({"summary": summary})
