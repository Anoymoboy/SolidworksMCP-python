"""Select the Q14 boundary curves (hole top edge, Sketch17) through the API, mark 1."""
import asyncio
from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter
from solidworks_mcp.adapters.solidworks.weldments import _flag
EDGE1 = [28.3851, 243.9537, 16.8857]
async def main():
    a = PyWin32Adapter({}); await a.connect()
    m = _flag(a.swApp, "ActiveDoc").ActiveDoc(); a.currentModel = m
    a._sf_select_entity(m, a._sf_pick(m, "edge", EDGE1), 1)
    a._sf_select_feature(m, "Sketch17", 1, append=True)
    sm = _flag(m.SelectionManager, "GetSelectedObjectCount2")
    print("selected", sm.GetSelectedObjectCount2(-1))
asyncio.run(main())
