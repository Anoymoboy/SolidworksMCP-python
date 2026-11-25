"""Surfacing benchmark Q3: list each face's area and every edge's ends + midpoint (mm)."""
import asyncio
from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter
from solidworks_mcp.adapters.solidworks.com_utils import as_list
from solidworks_mcp.adapters.solidworks.weldments import _flag

def r(p): return [round(v * 1000, 3) for v in p[:3]]

async def main():
    a = PyWin32Adapter({}); await a.connect()
    m = _flag(a.swApp, "ActiveDoc").ActiveDoc()
    for b in as_list(_flag(m, "GetBodies2").GetBodies2(1, False)):
        for i, f in enumerate(as_list(_flag(b, "GetFaces").GetFaces())):
            f = _flag(f, "GetArea", "GetEdges")
            print(f"face {i} area {f.GetArea()*1e6:.3f}")
            for e in as_list(f.GetEdges()):
                e = _flag(e, "GetCurve", "GetCurveParams3", "GetTwoAdjacentFaces2")
                c = _flag(e.GetCurve(), "Evaluate2"); p = e.GetCurveParams3()
                u = [p.UMinValue, (p.UMinValue + p.UMaxValue) / 2, p.UMaxValue]
                shared = len([x for x in as_list(e.GetTwoAdjacentFaces2()) if x is not None])
                print("   edge", "shared" if shared == 2 else "open  ", [r(c.Evaluate2(t, 0)) for t in u])
asyncio.run(main())
