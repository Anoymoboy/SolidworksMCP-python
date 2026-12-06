r"""Probe: notes on a part's 3D model (add-model-notes, task 1.1).

    $env:PYTHONPATH = "src"
    .venv\Scripts\python.exe -u spikes\annotations\probe_model_notes.py

A 60 x 40 x 10 mm plate. A note is inserted with the top face selected
(leader attached) and one with nothing selected; each is positioned with
SetPosition in model metres and read back through Extension.GetAnnotations
(type, text, position, attached entities, annotation view, leader). Then
one is deleted by selecting it. Only the probe's own part is closed,
without saving.
"""

# ruff: noqa: B023 - each lambda runs at once

from __future__ import annotations

import asyncio
import glob

from solidworks_mcp.adapters.base import ExtrusionParameters
from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter
from solidworks_mcp.adapters.solidworks.com_utils import flag
from solidworks_mcp.adapters.solidworks.io import _sw_type_info
from solidworks_mcp.adapters.solidworks.part_features import resolve_faces


def p(*a):
    print(*a, flush=True)


def template():
    found = sorted(glob.glob(r"C:\ProgramData\SOLIDWORKS\SOLIDWORKS 20*\templates\Part.PRTDOT"))
    return found[-1] if found else None


def tryp(label, fn):
    try:
        got = fn()
        p(label, got)
        return got
    except Exception as exc:  # noqa: BLE001
        p(label, "raised", repr(exc)[:300])
        return None


def null():
    import pythoncom
    import win32com.client as w

    return w.VARIANT(pythoncom.VT_DISPATCH, None)


def listing(a, label):
    model = _sw_type_info.flagged(a.currentModel, "IModelDoc2")
    ext = model.Extension
    flag(a, ext, "GetAnnotations", "GetAnnotationCount")
    anns = a._attempt(lambda: list(ext.GetAnnotations() or []), default=[])
    p(f"[{label}] {len(anns)} annotations; count {a._attempt(lambda: ext.GetAnnotationCount())}")
    out = []
    for ann in anns:
        ann = _sw_type_info.flagged(ann, "IAnnotation")
        flag(a, ann, "GetType", "GetPosition", "GetAttachedEntityTypes", "GetSpecificAnnotation", "GetLeaderCount", "IsDangling", "GetName", "GetAnnotationView" if False else "GetName")
        kind = a._attempt(lambda: ann.GetType())
        text = None
        if kind == 6:
            note = _sw_type_info.flagged(ann.GetSpecificAnnotation(), "INote")
            flag(a, note, "GetText", "IsAttached")
            text = a._attempt(lambda: note.GetText())
        p("   ", a._attempt(lambda: ann.GetName()), "type", kind, "text", text,
          "pos", a._attempt(lambda: [round(v * 1000, 3) for v in ann.GetPosition()]),
          "attached", a._attempt(lambda: ann.GetAttachedEntityTypes()),
          "leaders", a._attempt(lambda: ann.GetLeaderCount()),
          "dangling", a._attempt(lambda: ann.IsDangling()),
          "view", a._attempt(lambda: ann.AnnotationView.Name if ann.AnnotationView else None),
          "visible", a._attempt(lambda: ann.Visible))
        out.append(ann)
    return out


async def main():
    a = PyWin32Adapter({})
    await a.connect()
    title = None
    try:
        assert (await a.create_part(template=template())).is_success
        model = _sw_type_info.flagged(a.currentModel, "IModelDoc2")
        flag(a, model, "GetTitle", "InsertNote", "ClearSelection2", "ForceRebuild3", "DeleteSelection2" if False else "EditDelete")
        title = model.GetTitle()
        assert (await a.create_sketch("Front")).is_success
        assert (await a.add_rectangle(0, 0, 60, 40)).is_success
        assert (await a.exit_sketch()).is_success
        assert (await a.create_extrusion(ExtrusionParameters(depth=10))).is_success
        listing(a, "start")
        face = _sw_type_info.flagged(resolve_faces(a, [[30.0, 20.0, 10.0]])[0], "IFace2")
        ent = _sw_type_info.flagged(face, "IEntity")
        flag(a, ent, "Select4")
        model.ClearSelection2(True)
        tryp("select top face", lambda: ent.Select4(False, null()))
        n1 = tryp("InsertNote('MACHINE THIS FACE') with face", lambda: model.InsertNote("MACHINE THIS FACE"))
        if n1 is not None:
            n1 = _sw_type_info.flagged(n1, "INote")
            flag(a, n1, "GetAnnotation")
            ann = _sw_type_info.flagged(n1.GetAnnotation(), "IAnnotation")
            flag(a, ann, "SetPosition", "SetPosition2")
            tryp("SetPosition(0.08, 0.05, 0.02)", lambda: ann.SetPosition(0.08, 0.05, 0.02))
        model.ClearSelection2(True)
        n2 = tryp("InsertNote('PART NO. 1042') free", lambda: model.InsertNote("PART NO. 1042"))
        if n2 is not None:
            n2 = _sw_type_info.flagged(n2, "INote")
            flag(a, n2, "GetAnnotation")
            ann2 = _sw_type_info.flagged(n2.GetAnnotation(), "IAnnotation")
            flag(a, ann2, "SetPosition", "Select3")
            tryp("SetPosition(-0.02, 0.0, 0.0)", lambda: ann2.SetPosition(-0.02, 0.0, 0.0))
        tryp("ForceRebuild3", lambda: model.ForceRebuild3(False))
        anns = listing(a, "after inserts")
        if n2 is not None:
            model.ClearSelection2(True)
            flag(a, ann2, "Select2", "Select3")
            tryp("Select2(False, 0)", lambda: ann2.Select2(False, 0))
            ext = model.Extension
            flag(a, ext, "SelectByID2")
            if not a._attempt(lambda: model.SelectionManager.GetSelectedObjectCount2(-1)):
                tryp("SelectByID2 DetailItem2 NOTE", lambda: ext.SelectByID2("DetailItem2", "NOTE", 0, 0, 0, False, 0, null(), 0))
            tryp("selected count", lambda: model.SelectionManager.GetSelectedObjectCount2(-1))
            flag(a, model.Extension, "DeleteSelection2")
            tryp("Extension.DeleteSelection2(0)", lambda: model.Extension.DeleteSelection2(0))
            listing(a, "after delete")
    finally:
        if title:
            p("close", title, a._attempt(lambda: a.swApp.CloseDoc(title), default="X"))
        await a.disconnect()


if __name__ == "__main__":
    asyncio.run(main())
