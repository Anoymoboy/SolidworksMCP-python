import asyncio
from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter
from solidworks_mcp.adapters.solidworks.com_utils import as_list
from solidworks_mcp.adapters.solidworks.weldments import _flag
async def main():
    a = PyWin32Adapter({}); await a.connect()
    m = _flag(a.swApp, "ActiveDoc").ActiveDoc()
    for kind in (0, 1):
        for b in as_list(_flag(m, "GetBodies2").GetBodies2(kind, False)):
            b = _flag(b, "GetBodyBox")
            print(kind, b.Name, [round(v * 1000, 3) for v in b.GetBodyBox()])
asyncio.run(main())
