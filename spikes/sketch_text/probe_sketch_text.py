r"""Probe: sketch text (add-sketch-text, task 1.1).

One case per process, in process through the adapter:

    $env:PYTHONPATH = "src;spikes\sketch_edits"
    .venv\Scripts\python.exe -u spikes\sketch_text\probe_sketch_text.py <case>

A 60 x 40 x 10 mm plate; text sketched on its top face (Front plane at
z = 10 via a sketch on the face) or on the Front Plane, then extruded.
Only documents the probe opened are closed, without saving.

Cases: plain, format, boss.
"""

from __future__ import annotations

import asyncio
import sys

from probe_sketch_edits import open_titles, p, template, tryp

from solidworks_mcp.adapters.base import ExtrusionParameters
from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter
from solidworks_mcp.adapters.solidworks import part_features as pf
from solidworks_mcp.adapters.solidworks.com_utils import flag
from solidworks_mcp.adapters.solidworks.io import _sw_type_info

CASES = ("plain", "format", "format_once", "format_rebuild", "font", "boss")


def read_text(a, st, label):
    st = _sw_type_info.flagged(st, "ISketchText")
    flag(a, st, "GetTextFormat", "GetCoordinates", "GetEdges", "GetUseDocTextFormat")
    p(f"[{label}] text", tryp("  Text", lambda: st.Text))
    tryp("  GetCoordinates", lambda: st.GetCoordinates())
    tryp("  GetUseDocTextFormat", lambda: st.GetUseDocTextFormat())
    edges = tryp("  GetEdges", lambda: st.GetEdges())
    p("  edge count", None if edges is None else len(edges))
    tf = tryp("  GetTextFormat", lambda: st.GetTextFormat())
    if tf is not None:
        tf = _sw_type_info.flagged(tf, "ITextFormat")
        for name in ("CharHeight", "TypeFaceName", "WidthFactor", "CharSpacingFactor", "Bold", "Italic"):
            tryp(f"  {name}", lambda n=name: getattr(tf, n))
    return st, tf


def sketch_texts(a, label):
    sk = a._attempt(lambda: a.currentSketchManager.ActiveSketch) or a.currentSketch
    sk = _sw_type_info.flagged(sk, "ISketch")
    flag(a, sk, "GetSketchTextCount", "GetSketchTexts", "GetSketchSegments")
    tryp(f"[{label}] GetSketchTextCount", lambda: sk.GetSketchTextCount())
    segs = a._attempt(lambda: list(sk.GetSketchSegments() or []), default=[])
    p(f"[{label}] segments", len(segs))


async def text_in_sketch(a, plane, text, x=0.005, y=0.015):
    assert (await a.create_sketch(plane)).is_success
    model = a.currentModel
    flag(a, model, "InsertSketchText")
    st = tryp(
        f"InsertSketchText({x}, {y}, 0, {text!r}, 0, 0, 0, 100, 100)",
        lambda: model.InsertSketchText(x, y, 0.0, text, 0, 0, 0, 100, 100),
    )
    p("  returned", type(st).__name__)
    sketch_texts(a, "after insert")
    return st


async def case_plain(a):
    assert (await a.create_part(template=template())).is_success
    st = await text_in_sketch(a, "Front", "AB")
    if st is not None:
        read_text(a, st, "plain")
    r = await a.exit_sketch()
    p("exit", r.is_success, r.error)
    r = await a.create_extrusion(ExtrusionParameters(depth=2))
    p("extrude", r.is_success, r.error)
    p("snapshot", pf.snapshot(a))


async def case_format(a):
    assert (await a.create_part(template=template())).is_success
    st = await text_in_sketch(a, "Front", "HI")
    st, tf = read_text(a, st, "before")
    if tf is not None:
        tryp("  set CharHeight 0.010", lambda: setattr(tf, "CharHeight", 0.010))
        tryp("  set TypeFaceName Arial", lambda: setattr(tf, "TypeFaceName", "Arial"))
        tryp("  SetTextFormat(False, tf)", lambda: st.SetTextFormat(False, tf))
        flag(a, st, "SetTextFormat")
        tryp("  SetTextFormat flagged", lambda: st.SetTextFormat(False, tf))
        tryp("  EditRebuild3", lambda: a.currentModel.EditRebuild3())
        read_text(a, st, "after")
    r = await a.exit_sketch()
    p("exit", r.is_success, r.error)
    r = await a.create_extrusion(ExtrusionParameters(depth=2))
    p("extrude", r.is_success, r.error)
    p("snapshot", pf.snapshot(a))


async def _format_variant(a, rebuild):
    assert (await a.create_part(template=template())).is_success
    st = await text_in_sketch(a, "Front", "HI")
    st, tf = read_text(a, st, "before")
    tf.CharHeight = 0.010
    flag(a, st, "SetTextFormat")
    tryp("  SetTextFormat(False, tf)", lambda: st.SetTextFormat(False, tf))
    r = await a.exit_sketch()
    p("exit", r.is_success, r.error)
    if rebuild:
        flag(a, a.currentModel, "ForceRebuild3")
        tryp("  ForceRebuild3", lambda: a.currentModel.ForceRebuild3(True))
    r = await a.create_extrusion(ExtrusionParameters(depth=2))
    p("extrude", r.is_success, r.error)
    p("snapshot", pf.snapshot(a))


async def case_format_once(a):
    await _format_variant(a, False)


async def case_format_rebuild(a):
    await _format_variant(a, True)


async def case_font(a):
    assert (await a.create_part(template=template())).is_success
    st = await text_in_sketch(a, "Front", "AB")
    st, tf = read_text(a, st, "before")
    tf.TypeFaceName = "NoSuchFontXyz"
    tf.Bold = True
    tf.Italic = True
    flag(a, st, "SetTextFormat")
    tryp("  SetTextFormat(False, tf)", lambda: st.SetTextFormat(False, tf))
    read_text(a, st, "after unknown font")


async def case_boss(a):
    assert (await a.create_part(template=template())).is_success
    assert (await a.create_sketch("Front")).is_success
    assert (await a.add_rectangle(0, 0, 60, 40)).is_success
    assert (await a.exit_sketch()).is_success
    assert (await a.create_extrusion(ExtrusionParameters(depth=10))).is_success
    p("plate", pf.snapshot(a))
    st = await text_in_sketch(a, "Front", "MCP", 0.010, 0.015)
    r = await a.exit_sketch()
    p("exit", r.is_success, r.error)
    r = await a.create_cut_extrude(ExtrusionParameters(depth=1))
    p("cut 1 mm", r.is_success, r.error)
    p("after cut", pf.snapshot(a))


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
        sys.exit(f"usage: probe_sketch_text.py {{{'|'.join(CASES)}}}")
    asyncio.run(main(sys.argv[1]))
