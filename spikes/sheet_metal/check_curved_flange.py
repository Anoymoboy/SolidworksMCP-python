"""Check: does the miter flange over line-arc-line run round the arc?

    $env:PYTHONPATH = "src;spikes\sheet_metal"
    .venv\Scripts\python.exe spikes\sheet_metal\check_curved_flange.py
"""

from __future__ import annotations

import asyncio
import math

from fastmcp import FastMCP
from probe_curved_flange import rolled

from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter
from solidworks_mcp.adapters.solidworks import sheet_metal as sm
from solidworks_mcp.adapters.solidworks.features import _BodyEntityPicker
from solidworks_mcp.tools.sheet_metal import register_sheet_metal_tools


async def main() -> None:
    a = PyWin32Adapter({})
    await a.connect()
    before = {d["title"] for d in (await a.list_open_documents()).data}
    mcp = FastMCP("p")
    await register_sheet_metal_tools(mcp, a, {})
    tools = {t.name: t.fn for t in await mcp.list_tools()}
    try:
        await rolled(a, tools)
        r = await tools["add_miter_flange"](
            {"edge_points_mm": [[30, 0, 0], [90, 30, 0], [30, 60, 0]], "profile_mm": [[0, 0, 0], [0, 0, 20]]}
        )
        print(r["status"])
        picker = _BodyEntityPicker(a)
        for label, p in (
            ("arc wall outer at 45deg z=10", [60 + 30 * math.cos(math.radians(45)), 30 + 30 * math.sin(math.radians(45)), 10]),
            ("arc wall mid r=29 z=10", [60 + 29, 30, 10]),
            ("arc wall outer r=30 z=10", [90, 30, 10]),
            ("straight wall y=1 z=10", [30, 1, 10]),
            ("straight wall outer y=0 z=10", [30, 0, 10]),
        ):
            near = picker.nearest("GetFaces", tuple(v / 1000 for v in p))
            face = sm._flag(near[0], "GetSurface")
            s = sm._flag(face.GetSurface(), "IsCylinder", "IsPlane")
            print(label, "nearest face mm", round(near[1] * 1000, 3), "cyl" if s.IsCylinder() else "plane" if s.IsPlane() else "other")
    finally:
        for doc in (await a.list_open_documents()).data:
            if doc["title"] not in before:
                a.swApp.CloseDoc(doc["title"])


if __name__ == "__main__":
    asyncio.run(main())
