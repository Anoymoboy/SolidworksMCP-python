r"""Probe: the drawing_breaks module end to end, at 1:2 (add-drawing-breaks-crops).

    $env:PYTHONPATH = "src"
    .venv\Scripts\python.exe -u spikes\drawings\probe_breaks_module.py <folder>

The 200 x 20 x 10 mm bar and the r 10 mm shaft; a drawing at 1:2 with two
bar views and a shaft view. Break model x 50-150 (hand: 100 mm out is 50 mm
of sheet, less the gap), crop a 15 mm circle, add the shaft's centerline.
"""

from __future__ import annotations

import asyncio
import glob
import os
import sys

from solidworks_mcp.adapters.base import ExtrusionParameters, RevolveParameters
from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter
from solidworks_mcp.adapters.solidworks import drawing_views as dv
from solidworks_mcp.adapters.solidworks.com_utils import flag
from solidworks_mcp.adapters.solidworks.drawing_breaks import SolidWorksDrawingBreaksMixin
from solidworks_mcp.adapters.solidworks.io import _sw_type_info


class Adapter(SolidWorksDrawingBreaksMixin, PyWin32Adapter):
    pass


def p(*a):
    print(*a, flush=True)


def template():
    found = sorted(glob.glob(r"C:\ProgramData\SOLIDWORKS\SOLIDWORKS 20*\templates\Part.PRTDOT"))
    return found[-1] if found else None


async def main(folder):
    os.makedirs(folder, exist_ok=True)
    a = Adapter({})
    await a.connect()
    titles = []
    try:
        bar = os.path.join(folder, "break_bar.SLDPRT")
        assert (await a.create_part(template=template())).is_success
        assert (await a.create_sketch("Front")).is_success
        assert (await a.add_rectangle(0, 0, 200, 20)).is_success
        assert (await a.exit_sketch()).is_success
        assert (await a.create_extrusion(ExtrusionParameters(depth=10))).is_success
        assert (await a.save_file(bar)).is_success
        m = _sw_type_info.flagged(a.currentModel, "IModelDoc2")
        flag(a, m, "GetTitle")
        titles.append(m.GetTitle())
        shaft = os.path.join(folder, "centre_shaft.SLDPRT")
        assert (await a.create_part(template=template())).is_success
        assert (await a.create_sketch("Front")).is_success
        assert (await a.add_centerline(-10, 0, 110, 0)).is_success
        assert (await a.add_rectangle(0, 0, 100, 10)).is_success
        assert (await a.exit_sketch()).is_success
        assert (await a.create_revolve(RevolveParameters(angle=360))).is_success
        assert (await a.save_file(shaft)).is_success
        m = _sw_type_info.flagged(a.currentModel, "IModelDoc2")
        flag(a, m, "GetTitle")
        titles.append(m.GetTitle())
        assert (await a.create_drawing()).is_success
        d = _sw_type_info.flagged(a.currentModel, "IModelDoc2")
        flag(a, d, "GetTitle")
        titles.insert(0, d.GetTitle())
        for path, y in ((bar, 220), (bar, 150), (shaft, 80)):
            r = await a.create_drawing_view({"model_path": path, "orientation": "front", "position_x": 150, "position_y": y})
            p("view", r.is_success, r.error)
        p("scale 1:2", (await a.set_sheet_scale(1, 2)).is_success)
        v1, v2, v3 = dv.names(a)[:3]
        p("break", await a.create_break_view(v1, [50, 10, 10], [150, 10, 10]))
        p("break again", await a.create_break_view(v2, [50, 10, 10], [50, 0, 10]))
        p("crop", await a.crop_view(v2, [20, 10, 10], 15))
        p("crop again", await a.crop_view(v2, [20, 10, 10], 15))
        p("centerlines", await a.add_centerlines(v3))
        p("centerlines on bar", await a.add_centerlines(v2))
    finally:
        if not os.environ.get("KEEP"):
            for t in titles:
                p("close", t, a._attempt(lambda t=t: a.swApp.CloseDoc(t), default="X"))


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1]))
