"""Read a boundary surface's per-curve settings, then set alignment (and optionally more)."""
import asyncio, math, sys
from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter
from solidworks_mcp.adapters.solidworks.com_utils import as_list
from solidworks_mcp.adapters.solidworks.weldments import _flag
from solidworks_mcp.adapters.solidworks.features import _null_callout
G = ["GetGuideTangencyType", "GetAlignmentType", "GetDraftAngle", "GetTangentLength", "GetDraftAngleReverseDirection"]
def show(d, tag):
    for i in range(2):
        print(tag, i, [(g[3:], getattr(d, g)(0, i)) for g in G])
def area(m, name):
    for b in as_list(_flag(m, "GetBodies2").GetBodies2(1, False)):
        if b.Name == name:
            return round(sum(_flag(f, "GetArea").GetArea() for f in as_list(_flag(b, "GetFaces").GetFaces())) * 1e6, 4)
async def main():
    name = sys.argv[1]
    a = PyWin32Adapter({}); await a.connect()
    m = _flag(a.swApp, "ActiveDoc").ActiveDoc()
    f = _flag(_flag(m, "FeatureByName").FeatureByName(name), "GetDefinition", "ModifyDefinition")
    d = _flag(f.GetDefinition(), "AccessSelections", "SetAlignmentType", *G)
    print("access", d.AccessSelections(m, _null_callout()))
    show(d, "before")
    d.SetAlignmentType(0, 0, 2); d.SetAlignmentType(0, 1, 1)
    print("modify", f.ModifyDefinition(d, m, _null_callout()))
    _flag(m, "ForceRebuild3").ForceRebuild3(True)
    d2 = _flag(_flag(m.FeatureByName(name), "GetDefinition").GetDefinition(), "AccessSelections", *G)
    d2.AccessSelections(m, _null_callout())
    show(d2, "after")
    print("area", area(m, name))
asyncio.run(main())
