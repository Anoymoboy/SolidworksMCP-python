"""Probe: export_flat_pattern on a part that was never saved (phase 9 close-out).

The plate with one 40 mm flange, built by the tools and never saved:
1. ExportToDWG2 with an empty model path (what the tool does today);
2. a copy saved with SaveAs3(copy) to a temp path, then ExportToDWG2 with
   that path as the model name (the part on screen stays unsaved);
3. the part saved properly, then ExportToDWG2 with its own path.

Closes only the documents it opened.

    $env:PYTHONPATH = "src;spikes\\sheet_metal"
    .venv\\Scripts\\python.exe spikes\\sheet_metal\\probe_dxf_unsaved.py <scratch dir>
"""

from __future__ import annotations

import asyncio
import os
import sys

from fastmcp import FastMCP

from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter
from solidworks_mcp.adapters.solidworks import sheet_metal as sm
from solidworks_mcp.tools.sheet_metal import register_sheet_metal_tools

_SW_EXPORT_SHEET_METAL = 1
_SAVE_COPY = 2  # swSaveAsOptions_Copy
_SAVE_SILENT = 1


def export(part, out: str, model_path: str):
    ok = part.ExportToDWG2(out, model_path, _SW_EXPORT_SHEET_METAL, True, None, False, False, 1, None)
    return ok, os.path.exists(out) and os.path.getsize(out)


async def main(scratch: str) -> None:
    a = PyWin32Adapter({})
    await a.connect()
    mcp = FastMCP("p")
    await register_sheet_metal_tools(mcp, a, {})
    t = {tool.name: tool.fn for tool in await mcp.list_tools()}
    try:
        assert (await a.create_part()).is_success
        sk = await a.create_sketch("Top")
        assert (await a.add_rectangle(-50, -30, 50, 30)).is_success
        assert (await a.exit_sketch()).is_success
        assert (await t["create_base_flange"]({"sketch_name": sk.data, "thickness_mm": 2, "bend_radius_mm": 2}))["status"] == "success"
        assert (await t["add_edge_flange"]({"edge_points_mm": [[0, 0, -30]], "length_mm": 40}))["status"] == "success"
        model = sm._flag(a.currentModel, "GetPathName", "GetTitle")
        part = sm._flag(a.currentModel, "ExportToDWG2")
        print("path", repr(model.GetPathName()), "title", model.GetTitle())
        print("1 empty path:", export(part, os.path.join(scratch, "p1.dxf"), ""))
        copy = os.path.join(scratch, "probe_copy.SLDPRT")
        doc = sm._flag(a.currentModel, "SaveAs3")
        saved = doc.SaveAs3(copy, 0, _SAVE_COPY | _SAVE_SILENT)
        print("copy saved", saved, os.path.exists(copy), "path now", repr(model.GetPathName()))
        print("2 copy path:", export(part, os.path.join(scratch, "p2.dxf"), copy))
        print("2b title:", export(part, os.path.join(scratch, "p2b.dxf"), model.GetTitle()))
    finally:
        m = a.currentModel
        if m is not None:
            sm._flag(a.swApp, "CloseDoc").CloseDoc(str(sm._flag(m, "GetTitle").GetTitle()))
        await a.disconnect()


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1]))
