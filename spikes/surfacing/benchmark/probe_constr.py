import asyncio
from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter
from solidworks_mcp.adapters.solidworks.com_utils import as_list
from solidworks_mcp.adapters.solidworks.weldments import _flag
async def main():
    a = PyWin32Adapter({}); await a.connect()
    m = _flag(a.swApp, "ActiveDoc").ActiveDoc()
    sk = _flag(_flag(_flag(m, "FeatureByName").FeatureByName("Sketch1"), "GetSpecificFeature2").GetSpecificFeature2(), "GetSketchSegments")
    for s in as_list(sk.GetSketchSegments())[12:16]:
        v = s.ConstructionGeometry
        print("raw", type(v), v if not callable(v) else "callable")
        s2 = _flag(s, "GetType", "GetLength")
        v2 = s2.ConstructionGeometry
        print("after flag", type(v2), v2 if not callable(v2) else "callable")
asyncio.run(main())
