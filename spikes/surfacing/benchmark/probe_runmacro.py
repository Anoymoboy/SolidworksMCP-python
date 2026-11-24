"""Replay the recorded boundary macro in the active doc and report the new surface."""
import asyncio, os, sys
from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter
from solidworks_mcp.adapters.solidworks.com_utils import as_list
from solidworks_mcp.adapters.solidworks.weldments import _flag
from solidworks_mcp.adapters.solidworks.surface_extras import _byref
async def main():
    a = PyWin32Adapter({}); await a.connect()
    app = _flag(a.swApp, "RunMacro2")
    m = _flag(app, "ActiveDoc").ActiveDoc(); a.currentModel = m
    before = {n for n, _ in a._sf_tree(m)}
    err = _byref("int")
    module = sys.argv[2] if len(sys.argv) > 2 else "boundary_q141"
    print("run", app.RunMacro2(sys.argv[1], module, "main", 0, err), err.value)
    new = [n for n, _ in a._sf_tree(m) if n not in before]
    for b in as_list(_flag(m, "GetBodies2").GetBodies2(1, False)):
        if b.Name in new:
            print(b.Name, round(sum(_flag(f, "GetArea").GetArea() for f in as_list(_flag(b, "GetFaces").GetFaces())) * 1e6, 4))
asyncio.run(main())
