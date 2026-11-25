import asyncio, sys
from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter
from solidworks_mcp.adapters.solidworks.weldments import _flag
async def main():
    a = PyWin32Adapter({}); await a.connect()
    m = _flag(a.swApp, "ActiveDoc").ActiveDoc()
    f = _flag(_flag(m, "FeatureByName").FeatureByName(sys.argv[1]), "GetErrorCode2", "GetTypeName2")
    print(f.GetTypeName2(), f.GetErrorCode2())
asyncio.run(main())
