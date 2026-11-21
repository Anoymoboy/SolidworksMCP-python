"""Probe: delete-and-patch a fillet face on a block."""
from __future__ import annotations
import asyncio, math
from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter
from solidworks_mcp.adapters.base import ExtrusionParameters

async def main():
    a = PyWin32Adapter({}); await a.connect(); app = a.swApp
    for mode in ("delete_and_patch", "delete_and_fill"):
        await a.create_part()
        await a.create_sketch("Top"); await a.add_rectangle(0, 0, 40, 30); await a.exit_sketch()
        await a.create_extrusion(ExtrusionParameters(depth=20))
        f = await a.add_fillet(5, ["face:0.02,0.02,-0.03"]) if False else await a.add_fillet(5, ["0.04,0.02,-0.015"])
        print("fillet", f.is_success, f.error)
        # fillet face midpoint on the edge x=40,y=20 rounded r5: centre (35,15), point at 45deg
        p = [35 + 5 * math.cos(math.pi / 4), 15 + 5 * math.sin(math.pi / 4), -15]
        r = await a.delete_face([p], mode)
        print(mode, r.is_success, r.error if not r.is_success else r.data["solid_bodies"])
        app.CloseAllDocuments(True)

asyncio.run(main())
