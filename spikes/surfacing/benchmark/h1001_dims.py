import asyncio
from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter
from solidworks_mcp.adapters.solidworks.com_utils import as_list
from solidworks_mcp.adapters.solidworks.weldments import _flag
async def main():
    a = PyWin32Adapter({}); await a.connect()
    m = _flag(a.swApp, "ActiveDoc").ActiveDoc()
    for name in ["Sketch1", "Revolve1", "Fillet1", "Fillet2", "Shell1", "Sketch3", "Helix/Spiral1", "Sweep1"]:
        f = _flag(_flag(m, "FeatureByName").FeatureByName(name), "GetFirstDisplayDimension", "GetNextDisplayDimension", "GetTypeName2")
        d = f.GetFirstDisplayDimension()
        out = []
        while d is not None:
            dim = _flag(_flag(d, "GetDimension2").GetDimension2(0), "GetSystemValue3", "GetNameForSelection")
            out.append((dim.FullName, round(dim.SystemValue * 1000, 4)))
            d = f.GetNextDisplayDimension(d)
        print(name, f.GetTypeName2(), out)
    sk = _flag(_flag(m.FeatureByName("Sketch1"), "GetSpecificFeature2").GetSpecificFeature2(), "GetConstrainedStatus")
    print("constrained status", sk.GetConstrainedStatus())
    rm = _flag(sk.RelationManager, "GetRelationsCount", "GetRelations")
    print("relations", rm.GetRelationsCount(0))
    for r in as_list(rm.GetRelations(0)):
        print("  rel type", _flag(r, "GetRelationType").GetRelationType())
asyncio.run(main())
