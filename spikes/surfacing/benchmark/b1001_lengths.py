"""Surfacing benchmark B1001: compare redrawn spline lengths with the originals."""
import asyncio, sys
from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter
from solidworks_mcp.adapters.solidworks.com_utils import as_list
from solidworks_mcp.adapters.solidworks.weldments import _flag

async def main():
    a = PyWin32Adapter({}); await a.connect()
    m = _flag(a.swApp, "ActiveDoc").ActiveDoc()
    for name in sys.argv[1:]:
        sk = _flag(_flag(_flag(m, "FeatureByName").FeatureByName(name), "GetSpecificFeature2").GetSpecificFeature2(), "GetSketchSegments")
        print(name, [round(_flag(s, "GetLength").GetLength() * 1000, 4) for s in as_list(sk.GetSketchSegments())])
asyncio.run(main())
