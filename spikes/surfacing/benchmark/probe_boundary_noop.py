"""ModifyDefinition with no change, on a named boundary surface of the active doc."""
import asyncio, sys
from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter
from solidworks_mcp.adapters.solidworks.weldments import _flag
from solidworks_mcp.adapters.solidworks.features import _null_callout
async def main():
    a = PyWin32Adapter({}); await a.connect()
    m = _flag(a.swApp, "ActiveDoc").ActiveDoc()
    for name in sys.argv[1:]:
        f = _flag(_flag(m, "FeatureByName").FeatureByName(name), "GetDefinition", "ModifyDefinition", "GetErrorCode2")
        d = _flag(f.GetDefinition(), "AccessSelections", "ReleaseSelectionAccess")
        print(name, "access", d.AccessSelections(m, _null_callout()), "modify", f.ModifyDefinition(d, m, _null_callout()))
asyncio.run(main())
