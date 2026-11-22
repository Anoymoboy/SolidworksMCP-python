"""surfacing benchmark Q2: interior points on the top and side faces (face UV midpoints)."""
import asyncio
from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter
from solidworks_mcp.adapters.solidworks.com_utils import as_list
from solidworks_mcp.adapters.solidworks.weldments import _flag

async def main():
    a = PyWin32Adapter({}); await a.connect()
    m = _flag(a.swApp, "ActiveDoc").ActiveDoc()
    for b in as_list(_flag(m, "GetBodies2").GetBodies2(1, False)):
        b = _flag(b, "GetFaces", "Name")
        for f in as_list(b.GetFaces()):
            f = _flag(f, "GetUVBounds", "GetSurface", "GetArea")
            u0, u1, v0, v1 = f.GetUVBounds()
            s = _flag(f.GetSurface(), "Evaluate")
            for fu, fv in ((0.5, 0.5), (0.5, 0.2), (0.5, 0.8), (0.2, 0.5), (0.8, 0.5)):
                p = s.Evaluate(u0 + (u1 - u0) * fu, v0 + (v1 - v0) * fv, 0, 0)
                print(b.Name, fu, fv, [round(x * 1000, 3) for x in p[:3]])
asyncio.run(main())
