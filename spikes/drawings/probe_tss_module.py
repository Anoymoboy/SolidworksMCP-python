r"""Probe: scale_body, rename_sheet, reorder_sheets and add_general_table end to end.

    $env:PYTHONPATH = "src"
    .venv\Scripts\python.exe -u spikes\drawings\probe_tss_module.py <folder>
"""

from __future__ import annotations

import asyncio
import glob
import sys

from solidworks_mcp.adapters.base import ExtrusionParameters
from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter
from solidworks_mcp.adapters.solidworks.body_scale import SolidWorksScaleBodyMixin
from solidworks_mcp.adapters.solidworks.com_utils import flag
from solidworks_mcp.adapters.solidworks.drawing_tables import SolidWorksDrawingTablesMixin
from solidworks_mcp.adapters.solidworks.io import _sw_type_info


class Adapter(SolidWorksScaleBodyMixin, SolidWorksDrawingTablesMixin, PyWin32Adapter):
    pass


def template():
    found = sorted(glob.glob(r"C:\ProgramData\SOLIDWORKS\SOLIDWORKS 20*\templates\Part.PRTDOT"))
    return found[-1] if found else None


async def main(folder):
    a = Adapter({})
    await a.connect()
    titles = []
    try:
        assert (await a.create_part(template=template())).is_success
        m = _sw_type_info.flagged(a.currentModel, "IModelDoc2")
        flag(a, m, "GetTitle")
        titles.append(m.GetTitle())
        assert (await a.create_sketch("Front")).is_success
        assert (await a.add_rectangle(0, 0, 20, 10)).is_success
        assert (await a.exit_sketch()).is_success
        assert (await a.create_extrusion(ExtrusionParameters(depth=30))).is_success
        print("scale", await a.scale_body([1, 2, 3], "centroid"), flush=True)
        print("scale bad", (await a.scale_body(0)).error, flush=True)
        assert (await a.create_drawing()).is_success
        d = _sw_type_info.flagged(a.currentModel, "IModelDoc2")
        flag(a, d, "GetTitle")
        titles.insert(0, d.GetTitle())
        await a.add_sheet()
        print("rename", (await a.rename_sheet("Sheet2", "Details")).data["name"], flush=True)
        print("rename dup", (await a.rename_sheet("Sheet1", "details")).error, flush=True)
        r = await a.reorder_sheets(["Details", "Sheet1"])
        print("reorder", r.is_success, r.error, [s["name"] for s in (r.data or {}).get("sheets", [])], flush=True)
        print("reorder bad", (await a.reorder_sheets(["Details"])).error, flush=True)
        t = await a.add_general_table([["Item", "Qty"], ["Bolt M6", 4], ["Nut M6", None]], [30, 250])
        print("table", t.is_success, t.error, t.data, flush=True)
    finally:
        for t in titles:
            print("close", a._attempt(lambda t=t: a.swApp.CloseDoc(t), default="X"), flush=True)


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1]))
