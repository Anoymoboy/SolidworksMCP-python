import asyncio, sys
from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter
from solidworks_mcp.adapters.solidworks.weldments import _flag
async def main():
    a = PyWin32Adapter({}); await a.connect()
    m = _flag(a.swApp, "ActiveDoc").ActiveDoc()
    _flag(m, "FeatureByName", "ClearSelection2", "EditDelete")
    f = m.FeatureByName(sys.argv[1])
    if f is None: print("none"); return
    m.ClearSelection2(True); _flag(f, "Select2").Select2(False, 0); print("deleted", m.EditDelete())
asyncio.run(main())
