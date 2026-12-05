r"""Probe: sketch trim, extend and convert entities (add-sketch-edits, task 1.1).

One case per process, in process through the adapter:

    $env:PYTHONPATH = "src"
    .venv\Scripts\python.exe -u spikes\sketch_edits\probe_sketch_edits.py <case>

Sketches go on the Top Plane so sketch coordinates (x, y) differ from model
coordinates (x, 0, -y): the probe tells which one each call takes. Only
documents the probe opened are closed, without saving.

Cases: trim, corner, extend, convert.
"""

from __future__ import annotations

import asyncio
import glob
import sys

from solidworks_mcp.adapters.base import ExtrusionParameters
from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter
from solidworks_mcp.adapters.solidworks.com_utils import flag
from solidworks_mcp.adapters.solidworks.io import _sw_type_info
from solidworks_mcp.adapters.solidworks.sketch import _select_sketch_entities

CASES = ("trim", "corner", "extend", "convert")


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
    except Exception as exc:  # noqa: BLE001 - a probe reports every failure
        p(label, "raised", repr(exc)[:300])
        return None


def manager(a):
    m = a.currentSketchManager
    flag(a, m, "SketchTrim", "SketchExtend", "SketchUseEdge3")
    return m


def segments(a, label):
    sk = a._attempt(lambda: a.currentSketchManager.ActiveSketch) or a.currentSketch
    sk = _sw_type_info.flagged(sk, "ISketch")
    flag(a, sk, "GetSketchSegments")
    segs = a._attempt(lambda: list(sk.GetSketchSegments() or []), default=[])
    p(f"[{label}] {len(segs)} segments")
    for s in segs:
        seg = _sw_type_info.flagged(s, "ISketchSegment")
        flag(a, seg, "GetType", "GetLength", "ConstructionGeometry")
        kind = a._attempt(lambda: seg.GetType())
        length = a._attempt(lambda: round(seg.GetLength() * 1000, 3))
        ends = None
        if kind == 0:
            line = _sw_type_info.flagged(s, "ISketchLine")
            flag(a, line, "GetStartPoint2", "GetEndPoint2")
            sp = a._attempt(lambda: line.GetStartPoint2())
            ep = a._attempt(lambda: line.GetEndPoint2())
            ends = [
                [round(sp.X * 1000, 3), round(sp.Y * 1000, 3)] if sp else None,
                [round(ep.X * 1000, 3), round(ep.Y * 1000, 3)] if ep else None,
            ]
        p("   seg type", kind, "length", length, "ends", ends)
    registry = {k: (v is not None) for k, v in a._sketch_entities.items()}
    p("   registry", registry)
    return segs


def select(a, *ids):
    a.currentModel.ClearSelection2(True)
    tryp(f"  select {ids}", lambda: _select_sketch_entities(a, list(ids), mark=0))


async def part(a):
    assert (await a.create_part(template=template())).is_success


async def case_trim(a):
    await part(a)
    assert (await a.create_sketch("Top")).is_success
    h = (await a.add_line(0, 10, 60, 10)).data
    v = (await a.add_line(30, -10, 30, 30)).data
    p("ids", h, v)
    segments(a, "before")
    m = manager(a)
    a.currentModel.ClearSelection2(True)
    tryp("SketchTrim(0, sketch 45,10) nothing selected", lambda: m.SketchTrim(0, 0.045, 0.010, 0))
    segments(a, "after unselected sketch-coords trim")
    select(a, h)
    tryp("SketchTrim(0, sketch 45,10) h selected", lambda: m.SketchTrim(0, 0.045, 0.010, 0))
    segments(a, "after selected sketch-coords trim")
    select(a, h)
    tryp("SketchTrim(0, model 45,0,-10) h selected", lambda: m.SketchTrim(0, 0.045, 0.0, -0.010))
    segments(a, "after model-coords trim")


async def case_corner(a):
    await part(a)
    assert (await a.create_sketch("Top")).is_success
    a1 = (await a.add_line(0, 0, 50, 0)).data
    b1 = (await a.add_line(60, 5, 60, 40)).data
    p("ids", a1, b1)
    segments(a, "before")
    m = manager(a)
    select(a, a1, b1)
    tryp("SketchTrim(1, sketch 55,2)", lambda: m.SketchTrim(1, 0.055, 0.002, 0))
    segments(a, "after corner")


async def case_extend(a):
    await part(a)
    assert (await a.create_sketch("Top")).is_success
    wall = (await a.add_line(60, -10, 60, 30)).data
    short = (await a.add_line(0, 10, 40, 10)).data
    p("ids", wall, short)
    segments(a, "before")
    m = manager(a)
    a.currentModel.ClearSelection2(True)
    tryp("SketchExtend(sketch 38,10) nothing selected", lambda: m.SketchExtend(0.038, 0.010, 0))
    segments(a, "after unselected extend")
    select(a, short)
    tryp("SketchExtend(sketch 38,10) selected", lambda: m.SketchExtend(0.038, 0.010, 0))
    segments(a, "after selected extend")


async def case_convert(a):
    import pythoncom
    import win32com.client as w

    null = w.VARIANT(pythoncom.VT_DISPATCH, None)
    await part(a)
    assert (await a.create_sketch("Front")).is_success
    assert (await a.add_rectangle(0, 0, 60, 40)).is_success
    assert (await a.exit_sketch()).is_success
    assert (await a.create_extrusion(ExtrusionParameters(depth=10))).is_success
    assert (await a.create_sketch("Front")).is_success
    segments(a, "empty sketch on Front")
    m = manager(a)
    ext = a.currentModel.Extension
    a.currentModel.ClearSelection2(True)
    tryp("  select face at model (30, 20, 0)", lambda: ext.SelectByID2("", "FACE", 0.030, 0.020, 0.0, False, 0, null, 0))
    tryp("SketchUseEdge3(False, False)", lambda: m.SketchUseEdge3(False, False))
    segs = segments(a, "after convert face")
    a.currentModel.ClearSelection2(True)
    tryp("  select edge at model (30, 40, 10)", lambda: ext.SelectByID2("", "EDGE", 0.030, 0.040, 0.010, False, 0, null, 0))
    tryp("SketchUseEdge3(False, False) on an edge", lambda: m.SketchUseEdge3(False, False))
    segments(a, "after convert edge")
    r = await a.exit_sketch()
    p("exit", r.is_success, r.error)
    r = await a.create_extrusion(ExtrusionParameters(depth=5, reverse_direction=True))
    p("extrude 5 reversed", r.is_success, r.error)
    vol = await a.get_body_mass_properties()
    p("volume", [b.get("volume_mm3") for b in (vol.data or {}).get("bodies", [])], "hand 24000 + 12000")
    return segs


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
        sys.exit(f"usage: probe_sketch_edits.py {{{'|'.join(CASES)}}}")
    asyncio.run(main(sys.argv[1]))
