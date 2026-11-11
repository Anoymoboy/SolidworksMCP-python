"""Task 1.1 probe, part 2: persistent face ids across rebuild and delete.

Runs on the active part left by probe_face_reads.py (a plate with a
countersink chamfer). Face dispatches go stale after ForceRebuild3, so every
comparison uses faces fetched *after* the rebuild.
"""

from __future__ import annotations

import json
from pathlib import Path

import pythoncom
from win32com.client import VARIANT, dynamic

NULL = VARIANT(pythoncom.VT_DISPATCH, None)


def flag(obj, *names):
    if obj is not None:
        obj._FlagAsMethod(*names)
    return obj


pythoncom.CoInitialize()
sw = dynamic.Dispatch(pythoncom.GetActiveObject("SldWorks.Application").QueryInterface(pythoncom.IID_IDispatch))
model = flag(sw.ActiveDoc, "ForceRebuild3", "EditDelete", "GetBodies2", "ClearSelection2", "GetPathName")
ext = flag(model.Extension, "SelectByID2", "GetPersistReference3", "GetObjectByPersistReference3")


def fresh_faces():
    body = flag(model.GetBodies2(0, False)[0], "GetFaces")
    out = []
    for f in body.GetFaces():
        flag(f, "GetSurface", "GetArea")
        out.append(f)
    return out


def is_cone(f):
    return flag(f.GetSurface(), "IsCone").IsCone()


def resolve(pid):
    st = VARIANT(pythoncom.VT_BYREF | pythoncom.VT_I4, -1)
    obj = ext.GetObjectByPersistReference3(VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_UI1, pid), st)
    return obj, st.value


def index_in(obj, faces):
    if obj is None:
        return None
    return [j for j, g in enumerate(faces) if g._oleobj_ == obj._oleobj_]


res = {}
faces = fresh_faces()
pids = [bytes(ext.GetPersistReference3(f)) for f in faces]
res["face_count"] = len(faces)
res["all_ids_distinct"] = len(set(pids)) == len(pids)

model.ForceRebuild3(True)
faces = fresh_faces()
after = [(index_in(*[resolve(p)[0]], faces), resolve(p)[1]) for p in pids]
res["after_rebuild"] = [{"was": i, "now": a, "status": s} for i, (a, s) in enumerate(after)]
res["after_rebuild_all_same_index"] = all(a == [i] for i, (a, _s) in enumerate(after))
res["ids_unchanged_after_rebuild"] = [bytes(ext.GetPersistReference3(f)) for f in faces] == pids

cone = [i for i, f in enumerate(faces) if is_cone(f)]
res["cone_index"] = cone
cone_pid = pids[cone[0]]
plane_pid = pids[0]
res["select_chamfer"] = ext.SelectByID2("Chamfer1", "BODYFEATURE", 0, 0, 0, False, 0, NULL, 0)
res["edit_delete"] = model.EditDelete()
model.ForceRebuild3(True)
faces = fresh_faces()
obj, st = resolve(cone_pid)
res["deleted_cone"] = {"status": st, "obj_is_none": obj is None, "matches_a_face": index_in(obj, faces)}
obj, st = resolve(plane_pid)
res["top_face_after_delete"] = {"status": st, "index": index_in(obj, faces)}
try:
    obj, st = resolve(b"\x00\x01\x02\x03")
    res["garbage"] = {"status": st, "obj_is_none": obj is None}
except Exception as exc:
    res["garbage"] = f"{type(exc).__name__}: {exc}"

print(json.dumps(res, indent=2))
Path(__file__).with_name("probe_persist_result.json").write_text(json.dumps(res, indent=2), encoding="utf-8")
