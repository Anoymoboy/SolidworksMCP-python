"""surfacing benchmark A1001 Q3: Delete Hole on the pad's two slots (IModelDoc2.InsertDeleteHole)."""
import asyncio
from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter
from solidworks_mcp.adapters.solidworks.com_utils import as_list
from solidworks_mcp.adapters.solidworks.weldments import _flag

SLOT_EDGES = [[127.999, 0.5639, -32.2778], [127.999, 0.5631, -23.6219],
              [120.0016, 0.7677, -32.2809], [120.0015, 0.768, -23.6218]]

async def main():
    a = PyWin32Adapter({}); await a.connect()
    m = _flag(a.swApp, "ActiveDoc").ActiveDoc(); a.currentModel = m
    _flag(m, "ClearSelection2", "InsertDeleteHole", "ForceRebuild3", "GetBodies2")
    m.ClearSelection2(True)
    for p in SLOT_EDGES:
        a._sf_select_entity(m, a._sf_pick(m, "edge", p), 0)
    print("InsertDeleteHole ->", m.InsertDeleteHole())
    m.ForceRebuild3(True)
    for b in as_list(m.GetBodies2(1, False)):
        b = _flag(b, "GetFaces")
        faces = [_flag(f, "GetArea") for f in as_list(b.GetFaces())]
        print(b.Name, len(faces), [round(f.GetArea() * 1e6, 4) for f in faces][:4],
              round(sum(f.GetArea() for f in faces) * 1e6, 4))
asyncio.run(main())
