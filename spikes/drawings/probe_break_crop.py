r"""Probe: break and crop drawing views (add-drawing-breaks-crops).

    $env:PYTHONPATH = "src"
    .venv\Scripts\python.exe -u spikes\drawings\probe_break_crop.py <folder>

A 200 x 20 mm bar (Front Plane rectangle, 10 mm thick) saved; a 1:1 drawing
gets two front views. View 1: ``IView.InsertBreak3`` vertical between model
x = 50 and 150 (sheet positions in metres), then ``IDrawingDoc.BreakView``;
its outline before and after. View 2: a circle r 15 mm sketched in it about
model (20, 10), selected, ``IView.Crop2(False, False, 0)``; outline before and
after, ``IsCropped``.

Hand: the broken view shrinks by about 100 mm less the gap; the cropped view
shrinks to about the circle's 30 mm box.
"""

# ruff: noqa: B023 - each lambda runs at once

from __future__ import annotations

import asyncio
import glob
import os
import sys

from solidworks_mcp.adapters.base import ExtrusionParameters
from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter
from solidworks_mcp.adapters.solidworks import drawing_views as dv
from solidworks_mcp.adapters.solidworks.com_utils import flag
from solidworks_mcp.adapters.solidworks.io import _sw_type_info


def p(*a):
    print(*a, flush=True)


def tryp(label, fn):
    try:
        got = fn()
        p(label, got)
        return got
    except Exception as exc:  # noqa: BLE001
        p(label, "raised", repr(exc)[:300])
        return None


def template():
    found = sorted(glob.glob(r"C:\ProgramData\SOLIDWORKS\SOLIDWORKS 20*\templates\Part.PRTDOT"))
    return found[-1] if found else None


async def main(folder):
    os.makedirs(folder, exist_ok=True)
    a = PyWin32Adapter({})
    await a.connect()
    titles = []
    try:
        path = os.path.join(folder, "break_bar.SLDPRT")
        assert (await a.create_part(template=template())).is_success
        assert (await a.create_sketch("Front")).is_success
        assert (await a.add_rectangle(0, 0, 200, 20)).is_success
        assert (await a.exit_sketch()).is_success
        assert (await a.create_extrusion(ExtrusionParameters(depth=10))).is_success
        assert (await a.save_file(path)).is_success
        m = _sw_type_info.flagged(a.currentModel, "IModelDoc2")
        flag(a, m, "GetTitle")
        titles.append(m.GetTitle())
        assert (await a.create_drawing()).is_success
        d = _sw_type_info.flagged(a.currentModel, "IModelDoc2")
        flag(a, d, "GetTitle")
        titles.insert(0, d.GetTitle())
        for y in (200, 100):
            r = await a.create_drawing_view({"model_path": path, "orientation": "front", "position_x": 150, "position_y": y})
            p("view", r.is_success, r.error, (r.data or {}).get("name"))
        p("scale", (await a.set_sheet_scale(1, 1)).is_success)
        view_names = dv.names(a)
        p("views", view_names)

        def probe():
            first, second = [n for n in view_names][:2]
            found = dv.view(a, first)
            info = dv.read(a, found)
            xform = dv.transform(a, found)
            p("v1 outline before", info["outline_mm"], "scale", info["scale_decimal"])
            x1 = dv.to_sheet(xform, [50, 10, 10])
            x2 = dv.to_sheet(xform, [150, 10, 10])
            p("break at sheet mm", x1, x2)
            v = _sw_type_info.flagged(found, "IView")
            flag(a, v, "InsertBreak3", "InsertBreak2", "InsertBreak", "GetBreakLineCount2", "GetBreakLines")
            drawing = dv._drawing(a)
            flag(a, drawing, "BreakView", "UnBreakView", "ActivateView")
            dv._activate(a, first)
            m0 = _sw_type_info.flagged(a.currentModel, "IModelDoc2")
            ext0 = m0.Extension
            flag(a, ext0, "SelectByID2")
            brk = None
            for label, p1, p2 in (
                ("sheet m", x1[0] / 1000, x2[0] / 1000),
                ("model m", 0.05, 0.15),
                ("model m from centre", -0.05, 0.05),
            ):
                tryp("select view", lambda: ext0.SelectByID2(first, "DRAWINGVIEW", 0, 0, 0, False, 0, dv._null(), 0))
                brk = tryp(f"InsertBreak3 {label}", lambda: v.InsertBreak3(2, p1, p2, 2, 2, False))
                if brk is not None:
                    break
            p("break lines", a._attempt(lambda: v.GetBreakLineCount2(None)), a._attempt(lambda: v.GetBreakLineCount2))
            m2 = _sw_type_info.flagged(a.currentModel, "IModelDoc2")
            flag(a, m2, "ClearSelection2")
            m2.ClearSelection2(True)
            ext = m2.Extension
            flag(a, ext, "SelectByID2")
            tryp("select view", lambda: ext.SelectByID2(first, "DRAWINGVIEW", 0, 0, 0, False, 0, dv._null(), 0))
            tryp("BreakView", lambda: drawing.BreakView())
            m2.ClearSelection2(True)
            flag(a, m2, "EditRebuild3", "ForceRebuild3")
            p("v1 outline after", dv.read(a, dv.view(a, first))["outline_mm"])
            p("broken?", a._attempt(lambda: v.IsBroken()), a._attempt(lambda: v.GetBreakLineCount2(0)))
            tryp("rebuild", lambda: m2.ForceRebuild3(False))
            p("v1 outline after rebuild", dv.read(a, dv.view(a, first))["outline_mm"])

            found2 = dv.view(a, second)
            info2 = dv.read(a, found2)
            xf2 = dv.transform(a, found2)
            p("v2 outline before", info2["outline_mm"])
            v2a = _sw_type_info.flagged(found2, "IView")
            flag(a, v2a, "GetVisibleEntityCount2")
            for kind in (1, 2, 3, 4):
                p("  visible", kind, a._attempt(lambda kind=kind: v2a.GetVisibleEntityCount2(None, kind)))
            c = dv.to_sheet(xf2, [20, 10, 10])
            dv._activate(a, second)
            mgr = dv._sketch_manager(a)
            circle = tryp("circle", lambda: mgr.CreateCircleByRadius(c[0] / 1000, c[1] / 1000, 0, 0.015))
            v2 = _sw_type_info.flagged(found2, "IView")
            flag(a, v2, "Crop2", "Crop", "IsCropped")
            m2.ClearSelection2(True)
            seg = _sw_type_info.flagged(circle, "ISketchSegment")
            flag(a, seg, "Select4")
            tryp("select circle", lambda: seg.Select4(False, dv._null()))
            tryp("Crop2", lambda: v2.Crop2(False, False, 0))
            p("cropped", a._attempt(lambda: v2.IsCropped()))
            p("v2 outline after", dv.read(a, dv.view(a, second))["outline_mm"])
            tryp("rebuild", lambda: m2.ForceRebuild3(False))
            p("v2 outline after rebuild", dv.read(a, dv.view(a, second))["outline_mm"])
            for kind in (1, 2, 3, 4):
                p("  visible after", kind, a._attempt(lambda kind=kind: v2a.GetVisibleEntityCount2(None, kind)))

        r = a._handle_com_operation("probe", probe)
        p("probe", r.is_success, r.error)
    finally:
        if not os.environ.get("KEEP"):
            for t in titles:
                p("close", t, a._attempt(lambda t=t: a.swApp.CloseDoc(t), default="X"))


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1]))
