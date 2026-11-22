"""B via composite: planar surface from the last CompositeCurve feature (selected by name, mark 0)."""
import asyncio
from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter
from solidworks_mcp.adapters.solidworks.weldments import _flag

async def main():
    a = PyWin32Adapter({}); await a.connect()
    m = _flag(a.swApp, "ActiveDoc").ActiveDoc(); a.currentModel = m
    comp = [n for n, t in a._sf_tree(m) if t == "CompositeCurve"][-1]
    r = await a.create_planar_surface(sketch_name=comp)
    print(comp, r.is_success, r.error, r.data and r.data.get("new_surface_bodies"))
asyncio.run(main())
