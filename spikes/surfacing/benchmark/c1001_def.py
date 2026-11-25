"""Surfacing benchmark C1001: read/modify the ruled surface's definition.

usage: c1001_def.py FEATURE [ANGLE_DEG DIST_MM USE_VECTOR VX VY VZ]
"""
import asyncio, math, sys
from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter
from solidworks_mcp.adapters.solidworks.com_utils import as_list
from solidworks_mcp.adapters.solidworks.weldments import _flag
from solidworks_mcp.adapters.solidworks.surface_faces import _null_callout

def show(d):
    vec = d.DirectionVector
    print("Type", d.Type, "Angle", round(math.degrees(d.Angle), 4), "Distance", round(d.Distance * 1000, 4),
          "UseVector", d.UseVector, "Vector", list(vec.ArrayData) if vec else None, "Connect", d.Connect, "TrimAndKnit", d.TrimAndKnit)

async def main():
    a = PyWin32Adapter({}); await a.connect()
    m = _flag(a.swApp, "ActiveDoc").ActiveDoc()
    f = _flag(_flag(m, "FeatureByName").FeatureByName(sys.argv[1]), "GetDefinition", "ModifyDefinition")
    d = _flag(f.GetDefinition(), "AccessSelections", "ReleaseSelectionAccess")
    show(d)
    if len(sys.argv) > 2:
        ang, dist, usev = float(sys.argv[2]), float(sys.argv[3]), bool(int(sys.argv[4]))
        d.AccessSelections(m, _null_callout())
        d.Angle = math.radians(ang); d.Distance = dist / 1000
        d.UseVector = usev
        if usev:
            mu = _flag(a.swApp.GetMathUtility(), "CreateVector")
            d.UseVector = True
            d.DirectionVector = mu.CreateVector([float(v) for v in sys.argv[5:8]])
        print("modify:", f.ModifyDefinition(d, m, _null_callout()))
        _flag(m, "ForceRebuild3").ForceRebuild3(True)
        f2 = _flag(_flag(m, "FeatureByName").FeatureByName(sys.argv[1]), "GetDefinition")
        show(f2.GetDefinition())
    for b in as_list(_flag(m, "GetBodies2").GetBodies2(1, False)):
        b = _flag(b, "GetFaces")
        print(b.Name, round(sum(_flag(x, "GetArea").GetArea() for x in as_list(b.GetFaces())) * 1e6, 4))
asyncio.run(main())
