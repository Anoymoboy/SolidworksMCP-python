"""Task 1.2: InsertFillSurface2 options on the Q13 handle hole (4 edges).

usage: probe_fill.py CONTROL OPTIONS   (CONTROL 0 contact / 1 tangent / 2 curvature; OPTIONS bitmask, 1 = optimize)
"""
import asyncio, sys
import pythoncom, win32com.client as wc
from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter
from solidworks_mcp.adapters.solidworks.com_utils import as_list
from solidworks_mcp.adapters.solidworks.weldments import _flag

HOLE = [[29.683, 181.0471, 60.2345], [-28.1674, 187.6344, 41.0582], [28.3851, 243.9537, 16.8857], [88.011, 189.0097, 37.0047]]

async def main():
    control, options = int(sys.argv[1]), int(sys.argv[2])
    a = PyWin32Adapter({}); await a.connect()
    m = _flag(a.swApp, "ActiveDoc").ActiveDoc(); a.currentModel = m
    _flag(m, "ClearSelection2")
    before = {n for n, _ in a._sf_tree(m)}
    m.ClearSelection2(True)
    for p in HOLE:
        a._sf_select_entity(m, a._sf_pick(m, "edge", p), 1)
    controls = wc.VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_I4, [control] * len(HOLE))
    _flag(m.FeatureManager, "InsertFillSurface2").InsertFillSurface2(1, options, None, controls, None, None)
    new = [n for n, _ in a._sf_tree(m) if n not in before]
    for b in as_list(_flag(m, "GetBodies2").GetBodies2(1, False)):
        if b.Name in new:
            print(new, round(sum(_flag(f, "GetArea").GetArea() for f in as_list(_flag(b, "GetFaces").GetFaces())) * 1e6, 4))
    print("new", new)
asyncio.run(main())
