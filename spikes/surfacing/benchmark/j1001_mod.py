"""Modify the latest Boundary-Surface's per-curve conditions one step at a time.

usage: j1001_mod.py STEP...  where STEP is one of
  t:IDX:TYPE  a:IDX:ALIGN  d:IDX:DEG  l:IDX:LEN  r:IDX:0|1 (tangent reversed)  dr:IDX:0|1  v:IDX:PLANE
"""
import asyncio, math, sys
from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter
from solidworks_mcp.adapters.solidworks.com_utils import as_list
from solidworks_mcp.adapters.solidworks.weldments import _flag
from solidworks_mcp.adapters.solidworks.surface_faces import _null_callout

async def main():
    a = PyWin32Adapter({}); await a.connect()
    m = _flag(a.swApp, "ActiveDoc").ActiveDoc()
    _flag(m, "FeatureByName", "ForceRebuild3", "GetBodies2")
    name = [n for n in (f"Boundary-Surface{i}" for i in range(2, 40)) if m.FeatureByName(n) is not None][-1]
    feat = _flag(m.FeatureByName(name), "GetDefinition", "ModifyDefinition")
    names = ["AccessSelections", "ReleaseSelectionAccess", "SetGuideTangencyType", "SetDraftAngle", "SetTangentLength",
             "SetAlignmentType", "SetDirectionVector", "SetTangentDirectionReversed", "SetDraftAngleReverseDirection",
             "GetGuideTangencyType", "GetDraftAngle", "GetTangentLength", "GetAlignmentType", "GetCurvesCount"]
    d = _flag(feat.GetDefinition(), *names)
    print(name, "curves", d.GetCurvesCount(0), d.GetCurvesCount(1))
    for i in range(d.GetCurvesCount(0)):
        print(" before", i, d.GetGuideTangencyType(0, i), d.GetAlignmentType(0, i), d.GetDraftAngle(0, i), d.GetTangentLength(0, i))
    print("access", d.AccessSelections(m, _null_callout()))
    for step in sys.argv[1:]:
        k, idx, val = step.split(":")
        idx = int(idx)
        if k == "t": d.SetGuideTangencyType(0, idx, int(val))
        elif k == "a": d.SetAlignmentType(0, idx, int(val))
        elif k == "d": d.SetDraftAngle(0, idx, math.radians(float(val)))
        elif k == "l": d.SetTangentLength(0, idx, float(val))
        elif k == "r": d.SetTangentDirectionReversed(0, idx, bool(int(val)))
        elif k == "dr": d.SetDraftAngleReverseDirection(0, idx, bool(int(val)))
        elif k == "v": d.SetDirectionVector(0, idx, m.FeatureByName(val))
    print("modify", feat.ModifyDefinition(d, m, _null_callout()))
    m.ForceRebuild3(True)
    d2 = _flag(_flag(m.FeatureByName(name), "GetDefinition").GetDefinition(), *names)
    for i in range(d2.GetCurvesCount(0)):
        print(" after", i, d2.GetGuideTangencyType(0, i), d2.GetAlignmentType(0, i), round(math.degrees(d2.GetDraftAngle(0, i)), 3), d2.GetTangentLength(0, i))
    for b in as_list(m.GetBodies2(1, False)):
        b = _flag(b, "GetFaces", "GetBodyBox")
        if b.Name == name:
            print(b.Name, round(sum(_flag(f, "GetArea").GetArea() for f in as_list(b.GetFaces())) * 1e6, 4), [round(v * 1000, 2) for v in b.GetBodyBox()])
asyncio.run(main())
