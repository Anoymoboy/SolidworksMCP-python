"""Probe: InsertUntrimSurface2 argument variants on a half revolve and a trimmed plane."""
from __future__ import annotations
import asyncio, itertools
from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter
from solidworks_mcp.adapters.solidworks.weldments import _flag
from probe_basic import sheets

async def main():
    a = PyWin32Adapter({}); await a.connect(); app = a.swApp
    for (ftype, etype, dist), shape in itertools.product(((0, 0, 0.0), (0, 2, 1.0), (2, 2, 1.0), (0, 1, 1.0), (2, 0, 100.0)), ("revolve", "plane")):
        await a.create_part()
        if shape == "revolve":
            await a.create_sketch("Front"); await a.add_centerline(0, -10, 0, 50); await a.add_line(20, 0, 20, 30); await a.exit_sketch()
            await a.create_revolved_surface("Sketch1", 180); pt = [20, 15, 0]
        else:
            await a.create_sketch("Top"); await a.add_rectangle(-50, -50, 50, 50); await a.exit_sketch()
            await a.create_planar_surface("Sketch1"); await a.trim_surface([[25, 0, 10]], trim_tool="Right Plane"); pt = [25, 0, 10]
        m = _flag(a.currentModel, "ClearSelection2"); m.ClearSelection2(True)
        a._sf_select_entity(m, a._sf_pick(m, "face", pt), 0)
        f = _flag(m.FeatureManager, "InsertUntrimSurface2").InsertUntrimSurface2(ftype, etype, dist, False, False)
        print(shape, ftype, etype, dist, f is not None, sheets(m))
        app.CloseAllDocuments(True)

if __name__ == "__main__":
    asyncio.run(main())
