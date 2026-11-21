"""Probe: untrim a revolved cylinder trimmed in half by a plane."""
from __future__ import annotations
import asyncio
from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter
from probe_untrim import show

async def main():
    a = PyWin32Adapter({}); await a.connect(); app = a.swApp
    for edges in ("all", "external"):
        await a.create_part()
        await a.create_sketch("Front"); await a.add_centerline(0, -10, 0, 50); await a.add_line(20, 0, 20, 30); await a.exit_sketch()
        await a.create_revolved_surface("Sketch1", 180)
        show("half revolve", await a.list_surface_bodies())
        show(f"untrim {edges}", await a.untrim_surface([20, 15, 0], edges))
        app.CloseAllDocuments(True)

asyncio.run(main())
