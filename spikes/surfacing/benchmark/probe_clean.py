"""Delete every Boundary-Surface feature in the active doc."""
import asyncio
from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter
from solidworks_mcp.adapters.solidworks.weldments import _flag
async def main():
    a = PyWin32Adapter({}); await a.connect()
    m = _flag(a.swApp, "ActiveDoc").ActiveDoc(); a.currentModel = m
    _flag(m, "ClearSelection2", "EditDelete", "FeatureByName", "ForceRebuild3")
    names = [n for n, _ in a._sf_tree(m) if n.startswith("Boundary-Surface") and n != "Boundary-Surface1"]  # BS1 is the part's own
    for n in reversed(names):
        m.ClearSelection2(True)
        _flag(m.FeatureByName(n), "Select2").Select2(False, 0)
        m.EditDelete()
    m.ForceRebuild3(True)
    print("deleted", names, "left", [n for n, _ in a._sf_tree(m) if n.startswith("Boundary")])
asyncio.run(main())
