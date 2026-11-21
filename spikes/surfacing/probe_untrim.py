"""Probe: untrim cases: trimmed plane, plate with a hole (internal), half cylinder."""
from __future__ import annotations
import asyncio
from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter

def show(label, r):
    print(label, "OK" if r.is_success else "ERR", (r.data or {}).get("new_surface_bodies") if r.is_success else r.error)

async def main():
    a = PyWin32Adapter({}); await a.connect(); app = a.swApp
    for edges in ():
        await a.create_part()
        await a.create_sketch("Top"); await a.add_rectangle(-50, -50, 50, 50); await a.exit_sketch()
        await a.create_planar_surface("Sketch1")
        await a.trim_surface([[25, 0, 10]], trim_tool="Right Plane")
        show(f"trimmed plane {edges}", await a.untrim_surface([25, 0, 10], edges))
        app.CloseAllDocuments(True)
    for edges in ():
        await a.create_part()
        await a.create_sketch("Top"); await a.add_rectangle(0, 0, 40, 30); await a.add_circle(20, 15, 5); await a.exit_sketch()
        await a.create_planar_surface("Sketch1")
        show(f"plate+hole {edges}", await a.untrim_surface([5, 0, -5], edges))
        app.CloseAllDocuments(True)
    await a.create_part()
    await a.create_sketch("Front"); await a.add_arc(0, 0, -40, 0, 40, 0); await a.exit_sketch()
    await a.create_extruded_surface("Sketch1", 50)
    for p in ([0, -40, 25], [0, 40, 25], [0, -40, -25], [0, 40, -25]):
        try:
            a._sf_pick(a.currentModel, "face", p)
        except Exception as e:
            continue
        show(f"half cylinder {p}", await a.untrim_surface(p))
        show("list", await a.list_surface_bodies()) if False else None
        break
    app.CloseAllDocuments(True)

asyncio.run(main())
