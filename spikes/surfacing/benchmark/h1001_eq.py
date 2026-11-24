import asyncio
from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter
from solidworks_mcp.adapters.solidworks.weldments import _flag
async def main():
    a = PyWin32Adapter({}); await a.connect()
    m = _flag(a.swApp, "ActiveDoc").ActiveDoc()
    eq = _flag(_flag(m, "GetEquationMgr").GetEquationMgr(), "GetCount", "Equation")
    n = eq.GetCount()
    print("equations", n)
    for i in range(n):
        print(" ", eq.Equation(i))
asyncio.run(main())
