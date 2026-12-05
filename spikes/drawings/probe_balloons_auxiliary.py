r"""Probe: balloons and auxiliary views (add-balloons-auxiliary-views, task 1.1).

One case per process, in process through the adapter:

    $env:PYTHONPATH = "src"
    .venv\Scripts\python.exe -u spikes\drawings\probe_balloons_auxiliary.py <case>

Parts and assemblies are saved to a scratch folder; only documents the probe
opened are closed, without saving.

Cases: balloons, auxiliary.
"""

from __future__ import annotations

import asyncio
import glob
import os
import sys
import tempfile

from solidworks_mcp.adapters.base import ExtrusionParameters
from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter
from solidworks_mcp.adapters.solidworks import drawing_dimensions as dd
from solidworks_mcp.adapters.solidworks import drawing_views as dv
from solidworks_mcp.adapters.solidworks.com_utils import flag
from solidworks_mcp.adapters.solidworks.io import _sw_type_info

CASES = ("balloons", "auxiliary")
SCRATCH = os.path.join(tempfile.gettempdir(), "sw_probe_balloons")


def p(*a):
    print(*a, flush=True)


def template(kind="Part.PRTDOT"):
    found = sorted(glob.glob(rf"C:\ProgramData\SOLIDWORKS\SOLIDWORKS 20*\templates\{kind}"))
    return found[-1] if found else None


def tryp(label, fn):
    try:
        got = fn()
        p(label, got)
        return got
    except Exception as exc:  # noqa: BLE001 - a probe reports every failure
        p(label, "raised", repr(exc)[:300])
        return None


def null():
    import pythoncom
    import win32com.client as w

    return w.VARIANT(pythoncom.VT_DISPATCH, None)


async def block(a, path, depth):
    assert (await a.create_part(template=template())).is_success
    assert (await a.create_sketch("Front")).is_success
    assert (await a.add_rectangle(0, 0, 40, 30)).is_success
    assert (await a.exit_sketch()).is_success
    assert (await a.create_extrusion(ExtrusionParameters(depth=depth))).is_success
    assert (await a.save_file(path)).is_success
    return path


def notes(a, view_obj, label):
    flag(a, view_obj, "GetFirstNote")
    note = a._attempt(lambda: view_obj.GetFirstNote())
    count = 0
    while note is not None:
        n = _sw_type_info.flagged(note, "INote")
        flag(a, n, "GetText", "IsBomBalloon", "GetNext", "GetAnnotation", "GetBalloonStyle")
        ann = a._attempt(lambda: n.GetAnnotation())
        attached = None
        if ann is not None:
            an = _sw_type_info.flagged(ann, "IAnnotation")
            flag(a, an, "GetAttachedEntities3", "GetAttachedEntityTypes")
            attached = a._attempt(lambda: an.GetAttachedEntityTypes())
        p(
            f"  [{label}] note",
            repr(a._attempt(lambda: n.GetText())),
            "bom balloon",
            a._attempt(lambda: n.IsBomBalloon()),
            "style",
            a._attempt(lambda: n.GetBalloonStyle()),
            "attached",
            attached,
        )
        count += 1
        note = a._attempt(lambda: n.GetNext())
    p(f"  [{label}] {count} notes")


async def case_balloons(a):
    os.makedirs(SCRATCH, exist_ok=True)
    plate = await block(a, os.path.join(SCRATCH, "bal_plate.SLDPRT"), 5)
    brick = await block(a, os.path.join(SCRATCH, "bal_block.SLDPRT"), 20)
    assert (await a.create_assembly()).is_success
    assert (await a.insert_component(plate, 0.0, 0.0, 0.0)).is_success
    assert (await a.insert_component(brick, 0.06, 0.0, 0.0)).is_success
    asm = os.path.join(SCRATCH, "bal_asm.SLDASM")
    assert (await a.save_file(asm)).is_success
    assert (await a.create_drawing()).is_success
    r = await a.create_drawing_view({"model_path": asm, "orientation": "isometric", "position_x": 150, "position_y": 150})
    p("view", r.is_success, r.data, r.error)
    await a.set_sheet_scale(1, 1)
    name = r.data["name"]
    d = dv._drawing(a)
    flag(a, d, "CreateAutoBalloonOptions", "AutoBalloon5")
    v = dv.view(a, name)
    notes(a, v, "before")
    tryp("ActivateView", lambda: d.ActivateView(name))
    m = dv._model(a)
    tryp("select view", lambda: m.Extension.SelectByID2(name, "DRAWINGVIEW", 0, 0, 0, False, 0, null(), 0))
    opts = tryp("CreateAutoBalloonOptions", lambda: d.CreateAutoBalloonOptions())
    if opts is not None:
        for prop in ("Layout", "Style", "Size", "IgnoreMultiple", "ItemOrder", "ItemNumberStart", "UpperText"):
            tryp(f"  opts.{prop}", lambda pr=prop: getattr(opts, pr))
        tryp("  set Layout = 1", lambda: setattr(opts, "Layout", 1))
        tryp("  set IgnoreMultiple = True", lambda: setattr(opts, "IgnoreMultiple", True))
    got = tryp("AutoBalloon5", lambda: d.AutoBalloon5(opts))
    p("  returned", type(got).__name__, None if got is None else len(list(got)) if hasattr(got, "__len__") else got)
    m.ClearSelection2(True)
    notes(a, dv.view(a, name), "after")
    sheet_view = _sw_type_info.flagged(d.GetFirstView(), "IView")
    notes(a, sheet_view, "sheet after")


async def case_auxiliary(a):
    os.makedirs(SCRATCH, exist_ok=True)
    assert (await a.create_part(template=template())).is_success
    assert (await a.create_sketch("Front")).is_success
    for line in ((0, 0, 60, 0), (60, 0, 60, 20), (60, 20, 40, 40), (40, 40, 0, 40), (0, 40, 0, 0)):
        assert (await a.add_line(*line)).is_success
    assert (await a.exit_sketch()).is_success
    assert (await a.create_extrusion(ExtrusionParameters(depth=10))).is_success
    path = os.path.join(SCRATCH, "aux_part.SLDPRT")
    assert (await a.save_file(path)).is_success
    assert (await a.create_drawing()).is_success
    r = await a.create_drawing_view({"model_path": path, "orientation": "front", "position_x": 120, "position_y": 150})
    p("view", r.is_success, r.error)
    await a.set_sheet_scale(1, 1)
    name = r.data["name"]
    d = dv._drawing(a)
    flag(a, d, "CreateAuxiliaryViewAt2")
    v = dv.view(a, name)
    p("front", dv.read(a, v))
    tryp("ActivateView", lambda: d.ActivateView(name))
    m = dv._model(a)
    m.ClearSelection2(True)
    edge, dist = dd.nearest_edge(a, v, [50, 30, 10])
    p("nearest edge distance", dist)
    tryp("SelectEntity", lambda: v.SelectEntity(edge, False))
    out = dv.read(a, v)["outline_mm"]
    got = tryp(
        "CreateAuxiliaryViewAt2(up-right)",
        lambda: d.CreateAuxiliaryViewAt2((out[2] + 40) / 1000, (out[3] + 40) / 1000, 0, False, "A", True, False),
    )
    p("  returned", type(got).__name__)
    for n in dv.names(a):
        p("  ", dv.read(a, dv.view(a, n)))


def open_titles(a):
    docs = a._attempt(lambda: a.swApp.GetDocuments(), default=None) or []
    titles = []
    for doc in docs:
        doc = _sw_type_info.flagged(doc, "IModelDoc2")
        flag(a, doc, "GetTitle")
        title = a._attempt(lambda d=doc: d.GetTitle())
        if title:
            titles.append(str(title))
    return titles


async def main(case):
    a = PyWin32Adapter({})
    await a.connect()
    before = set(open_titles(a))
    p("already open (left alone)", sorted(before))
    try:
        await globals()[f"case_{case}"](a)
    finally:
        for title in open_titles(a):
            if title not in before:
                p("close", title, a._attempt(lambda t=title: a.swApp.CloseDoc(t), default="X"))
        await a.disconnect()


if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in CASES:
        sys.exit(f"usage: probe_balloons_auxiliary.py {{{'|'.join(CASES)}}}")
    asyncio.run(main(sys.argv[1]))
