r"""Probe: centerlines on a drawing view (add-drawing-breaks-crops).

    $env:PYTHONPATH = "src"
    .venv\Scripts\python.exe -u spikes\drawings\probe_centerlines.py <folder>

A shaft (r 10 mm, 100 mm long, revolved about a centerline along x) saved;
a 1:1 drawing gets its front view. The view selected, then
``IDrawingDoc.InsertCenterLine2``; the view's ``GetCenterLineCount`` and the
centerline's ends (``ICenterLine.GetLineCoordinates`` or similar) read.

Hand: one centerline along the shaft's axis, about 100 mm long at y = the
axis.
"""

# ruff: noqa: B023 - each lambda runs at once

from __future__ import annotations

import asyncio
import glob
import os
import sys

from solidworks_mcp.adapters.base import RevolveParameters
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
        path = os.path.join(folder, "centre_shaft.SLDPRT")
        assert (await a.create_part(template=template())).is_success
        assert (await a.create_sketch("Front")).is_success
        assert (await a.add_centerline(-10, 0, 110, 0)).is_success
        assert (await a.add_rectangle(0, 0, 100, 10)).is_success
        assert (await a.exit_sketch()).is_success
        r = await a.create_revolve(RevolveParameters(angle=360))
        p("revolve", r.is_success, r.error)
        assert (await a.save_file(path)).is_success
        m = _sw_type_info.flagged(a.currentModel, "IModelDoc2")
        flag(a, m, "GetTitle")
        titles.append(m.GetTitle())
        assert (await a.create_drawing()).is_success
        d = _sw_type_info.flagged(a.currentModel, "IModelDoc2")
        flag(a, d, "GetTitle")
        titles.insert(0, d.GetTitle())
        r = await a.create_drawing_view({"model_path": path, "orientation": "front", "position_x": 150, "position_y": 150})
        p("view", r.is_success, r.error)
        p("scale", (await a.set_sheet_scale(1, 1)).is_success)
        name = dv.names(a)[0]

        def probe():
            found = dv.view(a, name)
            v = _sw_type_info.flagged(found, "IView")
            flag(a, v, "GetCenterLineCount", "GetCenterLines", "GetFirstCenterLine")
            p("outline", dv.read(a, found)["outline_mm"])
            p("centerlines before", a._attempt(lambda: v.GetCenterLineCount()))
            model = _sw_type_info.flagged(a.currentModel, "IModelDoc2")
            flag(a, model, "ClearSelection2")
            ext = model.Extension
            flag(a, ext, "SelectByID2")
            drawing = dv._drawing(a)
            flag(a, drawing, "InsertCenterLine2")
            model.ClearSelection2(True)
            tryp("select view", lambda: ext.SelectByID2(name, "DRAWINGVIEW", 0, 0, 0, False, 0, dv._null(), 0))
            cl = tryp("InsertCenterLine2", lambda: drawing.InsertCenterLine2())
            model.ClearSelection2(True)
            p("centerlines after", a._attempt(lambda: v.GetCenterLineCount()))
            lines = a._attempt(lambda: v.GetCenterLines()) or ()
            for c in lines:
                c = _sw_type_info.flagged(c, "ICenterLine")
                flag(a, c, "GetLineCoordinates", "GetAnnotation")
                p("  coords", tryp("", lambda: c.GetLineCoordinates()))

        r = a._handle_com_operation("probe", probe)
        p("probe", r.is_success, r.error)
    finally:
        if not os.environ.get("KEEP"):
            for t in titles:
                p("close", t, a._attempt(lambda t=t: a.swApp.CloseDoc(t), default="X"))


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1]))
