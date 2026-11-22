"""Print each sweep body's edges: vertex ends, CurveParamData ends, and GetLength3."""
import asyncio
from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter
from solidworks_mcp.adapters.solidworks.com_utils import as_list
from solidworks_mcp.adapters.solidworks.weldments import _flag

def mm(p): return [round(v*1000, 2) for v in list(p)[:3]]

async def main():
    a = PyWin32Adapter({}); await a.connect()
    m = _flag(a.swApp, "ActiveDoc").ActiveDoc()
    for b in as_list(_flag(m, "GetBodies2").GetBodies2(1, False)):
        b = _flag(b, "GetEdges")
        if "Sweep" not in str(b.Name): continue
        print(b.Name)
        for e in as_list(b.GetEdges()):
            e = _flag(e, "GetCurve", "GetCurveParams3", "GetStartVertex", "GetEndVertex")
            p = e.GetCurveParams3()
            c = _flag(e.GetCurve(), "GetLength3", "GetTessPts")
            sv = e.GetStartVertex(); ev = e.GetEndVertex()
            vs = [mm(_flag(v, "GetPoint").GetPoint()) for v in (sv, ev) if v is not None]
            L = c.GetLength3(p.UMinValue, p.UMaxValue) * 1000
            print("  vertices", vs, "params", mm(p.StartPoint), mm(p.EndPoint), "len", round(L, 3))
asyncio.run(main())
