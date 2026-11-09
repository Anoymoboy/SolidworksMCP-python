"""Task 1.1 probe (add-list-faces): what do the new face reads return live?

Builds a 60 x 10 x 40 mm plate with two 8 mm through holes, a 12 mm boss
underneath and a 1 mm x 45 deg chamfer (countersink) on one hole's top rim,
then calls each COM member the design relies on once per face and records
the marshalling and return layout. Read-only apart from building its own
part (and deleting its own chamfer for the persistent-reference test).

Run with SOLIDWORKS open:
    .venv\\Scripts\\python.exe -I spikes\\list_faces\\probe_face_reads.py
"""

from __future__ import annotations

import json
import math
import time
import traceback
from pathlib import Path

import pythoncom
from win32com.client import VARIANT, dynamic

TEMPLATE = r"C:\ProgramData\SOLIDWORKS\SOLIDWORKS 2025\templates\Part.PRTDOT"
OUT = Path(__file__).with_name("probe_result.json")
NULL = VARIANT(pythoncom.VT_DISPATCH, None)
report: dict = {"steps": [], "faces": [], "persist": {}, "notes": []}


def flag(obj, *names):
    if obj is not None:
        obj._FlagAsMethod(*names)
    return obj


def note(key, value):
    report["steps"].append({key: value})
    print(f"{key}: {value}")


def safe(fn, default="<error>"):
    try:
        return fn()
    except Exception as exc:  # probe: record, carry on
        return f"{default}: {type(exc).__name__}: {exc}"


def r(v, n=6):
    try:
        return [round(float(x), n) for x in v]
    except TypeError:
        return v


pythoncom.CoInitialize()
sw = dynamic.Dispatch(pythoncom.GetActiveObject("SldWorks.Application").QueryInterface(pythoncom.IID_IDispatch))
flag(sw, "NewDocument", "RevisionNumber")
note("revision", sw.RevisionNumber())

# ------------------------------------------------------------------ build part
model = flag(sw.NewDocument(TEMPLATE, 0, 0, 0), "ClearSelection2", "ForceRebuild3", "EditDelete", "GetTitle")
ext = flag(model.Extension, "SelectByID2", "GetPersistReference3", "GetObjectByPersistReference3")
skm = flag(model.SketchManager, "InsertSketch", "CreateCenterRectangle", "CreateCircleByRadius")
fm = flag(model.FeatureManager, "FeatureExtrusion3", "InsertFeatureChamfer")


def extrude(depth_mm, reverse=False):
    return fm.FeatureExtrusion3(True, False, reverse, 0, 0, depth_mm / 1000, 0.0, False, False, False, False,
                                0.0, 0.0, False, False, False, False, True, False, True, 0, 0.0, False)


ext.SelectByID2("Top Plane", "PLANE", 0, 0, 0, False, 0, NULL, 0)
skm.InsertSketch(True)
skm.CreateCenterRectangle(0, 0, 0, 0.030, 0.020, 0)
skm.CreateCircleByRadius(-0.020, 0, 0, 0.004)
skm.CreateCircleByRadius(0.020, 0, 0, 0.004)
skm.InsertSketch(True)
note("plate", bool(extrude(10)))
model.ClearSelection2(True)

ext.SelectByID2("Top Plane", "PLANE", 0, 0, 0, False, 0, NULL, 0)
skm.InsertSketch(True)
skm.CreateCircleByRadius(0, 0, 0, 0.006)
skm.InsertSketch(True)
note("boss (downwards)", bool(extrude(10, reverse=True)))
model.ClearSelection2(True)
model.ForceRebuild3(True)

# countersink: chamfer the top rim of the +X hole (a point on the rim)
sel = ext.SelectByID2("", "EDGE", 0.024, 0.010, 0.0, False, 1, NULL, 0)
note("select hole rim", sel)
ch = fm.InsertFeatureChamfer(1, 1, 0.001, math.radians(45), 0.0, 0.0, 0.0, 0.0)
note("chamfer", getattr(ch, "Name", ch))
model.ClearSelection2(True)
model.ForceRebuild3(True)

# ------------------------------------------------------------------ faces
part = flag(model, "GetBodies2")
bodies = part.GetBodies2(0, False)
note("body count", len(bodies))
body = flag(bodies[0], "GetFaces")
faces = list(body.GetFaces())
note("face count", len(faces))

FACE_M = ("GetSurface", "GetArea", "GetBox", "GetLoopCount", "GetEdges", "GetEdgeCount",
          "FaceInSurfaceSense", "GetTessTriangleCount", "GetTessTriangles", "GetClosestPointOn")
SURF_M = ("IsPlane", "IsCylinder", "IsCone", "IsSphere", "IsTorus", "EvaluateAtPoint")


def kind(s):
    for name in ("IsPlane", "IsCylinder", "IsCone", "IsSphere", "IsTorus"):
        if getattr(s, name)():
            return name[2:].lower()
    return "other"


for i, f in enumerate(faces):
    flag(f, *FACE_M)
    s = flag(f.GetSurface(), *SURF_M)
    k = kind(s)
    rec = {"i": i, "surface": k, "area_mm2": round(f.GetArea() * 1e6, 3), "box_m": r(f.GetBox()),
           "loops": f.GetLoopCount(), "edge_count": f.GetEdgeCount(), "sense": f.FaceInSurfaceSense(),
           "Normal": r(f.Normal)}
    if k == "cylinder":
        rec["CylinderParams"] = r(s.CylinderParams)
    if k == "cone":
        rec["ConeParams"] = r(s.ConeParams)
    if k == "plane":
        rec["PlaneParams"] = r(s.PlaneParams)
    # tessellation
    n = f.GetTessTriangleCount()
    tri = safe(lambda: list(f.GetTessTriangles(True)))
    rec["tess_count"] = n
    rec["tess_len"] = len(tri) if isinstance(tri, list) else tri
    if isinstance(tri, list) and n:
        per = len(tri) // n
        rec["tess_floats_per_triangle"] = per
        best = None
        for t in range(n):
            p = tri[t * per:(t + 1) * per]
            a, b, c = p[0:3], p[3:6], p[6:9]
            ab = [b[j] - a[j] for j in range(3)]
            ac = [c[j] - a[j] for j in range(3)]
            cr = [ab[1] * ac[2] - ab[2] * ac[1], ab[2] * ac[0] - ab[0] * ac[2], ab[0] * ac[1] - ab[1] * ac[0]]
            area = 0.5 * math.sqrt(sum(x * x for x in cr))
            if best is None or area > best[0]:
                best = (area, [(a[j] + b[j] + c[j]) / 3 for j in range(3)])
        centroid = best[1]
        cp = list(f.GetClosestPointOn(*centroid))
        rec["centroid_mm"] = r([x * 1000 for x in centroid], 3)
        rec["closest_len"] = len(cp)
        rec["projected_mm"] = r([x * 1000 for x in cp[:3]], 3)
        rec["proj_dist_mm"] = round(math.dist(centroid, cp[:3]) * 1000, 5)
        ev = safe(lambda: list(s.EvaluateAtPoint(*cp[:3])))
        rec["EvaluateAtPoint_len"] = len(ev) if isinstance(ev, list) else ev
        rec["EvaluateAtPoint"] = r(ev) if isinstance(ev, list) else ev
    # adjacency by COM identity
    adj = []
    for e in f.GetEdges() or []:
        flag(e, "GetTwoAdjacentFaces2")
        pair = safe(lambda: list(e.GetTwoAdjacentFaces2()))
        if not isinstance(pair, list):
            adj.append(pair)
            continue
        for other in pair:
            if other is None:
                continue
            idx = [j for j, g in enumerate(faces) if g._oleobj_ == other._oleobj_]
            if idx and idx[0] != i:
                adj.append(idx[0])
    rec["adjacent"] = sorted(set(a for a in adj if isinstance(a, int)))
    rec["adjacent_errors"] = [a for a in adj if not isinstance(a, int)][:2]
    report["faces"].append(rec)
    print(json.dumps(rec))

# ------------------------------------------------------------------ persistent references
def out_int():
    return VARIANT(pythoncom.VT_BYREF | pythoncom.VT_I4, -1)


def resolve(pid_bytes):
    st = out_int()
    obj = ext.GetObjectByPersistReference3(VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_UI1, pid_bytes), st)
    if isinstance(obj, tuple):  # in case late binding returns (obj, status)
        obj, st_val = obj[0], obj[1]
    else:
        st_val = st.value
    return obj, st_val


def idx_of(obj):
    if obj is None:
        return None
    return [j for j, g in enumerate(faces) if g._oleobj_ == obj._oleobj_]


pr = {}
try:
    raw = ext.GetPersistReference3(faces[0])
    pr["type"] = type(raw).__name__
    pid = bytes(raw) if not isinstance(raw, (bytes, bytearray)) else bytes(raw)
    pr["len"] = len(pid)
    obj, st = resolve(pid)
    pr["roundtrip_status"] = st
    pr["roundtrip_same_face"] = idx_of(obj)
    pr["stable_second_call"] = bytes(ext.GetPersistReference3(faces[0])) == pid
    model.ForceRebuild3(True)
    obj, st = resolve(pid)
    pr["after_rebuild_status"] = st
    pr["after_rebuild_same_face"] = idx_of(obj)
    # the countersink cone, then delete the chamfer
    cone_i = [rec["i"] for rec in report["faces"] if rec["surface"] == "cone"]
    if cone_i:
        cone_pid = bytes(ext.GetPersistReference3(faces[cone_i[0]]))
        ok = ext.SelectByID2("Chamfer1", "BODYFEATURE", 0, 0, 0, False, 0, NULL, 0)
        pr["select_chamfer"] = ok
        pr["delete"] = model.EditDelete()
        model.ForceRebuild3(True)
        obj, st = resolve(cone_pid)
        pr["deleted_status"] = st
        pr["deleted_obj_is_none"] = obj is None
    pr["garbage_status"] = safe(lambda: resolve(b"\x00\x01\x02\x03")[1])
except Exception:
    pr["error"] = traceback.format_exc()
report["persist"] = pr
print(json.dumps(pr, indent=2))
OUT.write_text(json.dumps(report, indent=2), encoding="utf-8")
print("written", OUT)
