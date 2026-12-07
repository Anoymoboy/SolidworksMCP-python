r"""Probe: the drawing_symbols module end to end (add-drawing-symbols-layers).

    $env:PYTHONPATH = "src"
    .venv\Scripts\python.exe -u spikes\drawings\probe_symbols_module.py <folder>

The plate's front view at 1:1: a fillet weld on both sides of the top edge
(5 x 50, field, all around), an arrow-side square groove, datum target A1 on
the bottom edge, a hidden red layer made current, and the layer list.
"""

from __future__ import annotations

import asyncio
import glob
import os
import sys

from solidworks_mcp.adapters.base import ExtrusionParameters
from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter
from solidworks_mcp.adapters.solidworks import drawing_views as dv
from solidworks_mcp.adapters.solidworks.com_utils import flag
from solidworks_mcp.adapters.solidworks.drawing_symbols import SolidWorksDrawingSymbolsMixin
from solidworks_mcp.adapters.solidworks.io import _sw_type_info


class Adapter(SolidWorksDrawingSymbolsMixin, PyWin32Adapter):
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
        path = os.path.join(folder, "weld_plate.SLDPRT")
        assert (await a.create_part(template=template())).is_success
        assert (await a.create_sketch("Front")).is_success
        assert (await a.add_rectangle(0, 0, 60, 40)).is_success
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
        assert (await a.create_drawing_view({"model_path": path, "orientation": "front", "position_x": 150, "position_y": 150})).is_success
        assert (await a.set_sheet_scale(1, 1)).is_success
        name = dv.names(a)[0]
        p("weld both", await a.add_weld_symbol(name, [30, 40, 10], "fillet", 5, 50, "both", True, True))
        p("weld arrow", await a.add_weld_symbol(name, [60, 20, 10], "square", "3", None, "arrow"))
        p("weld off edge", await a.add_weld_symbol(name, [30, 20, 10], "fillet", 5))
        p("target", await a.add_datum_target(name, [30, 0, 10], "a1"))
        p("layer", await a.add_drawing_layer("Welds", "weld notes", [255, 0, 0], False, True))
        p("layer dup", await a.add_drawing_layer("Welds"))
        p("layers", await a.list_drawing_layers())
    finally:
        if not os.environ.get("KEEP"):
            for t in titles:
                p("close", t, a._attempt(lambda t=t: a.swApp.CloseDoc(t), default="X"))


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1]))
