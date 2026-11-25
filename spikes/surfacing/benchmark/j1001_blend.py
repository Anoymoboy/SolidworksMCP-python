"""Surfacing benchmark J1001 Q14: boundary surface Edge 1 (hole top edge) -> Edge 2 (R65 arc alone in Sketch18).

usage: j1001_blend.py [REV1 REV2 DRAFTREV2]   (0/1 flags to flip tangent / draft directions)
Edge 1: curvature to face, align with other geometry, draft 0, tangent length 2.
Edge 2: direction vector Front Plane, align with next section, draft 15, tangent length 0.5.
"""
import asyncio, math, sys
from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter
from solidworks_mcp.adapters.solidworks.com_utils import as_list
from solidworks_mcp.adapters.solidworks.weldments import _flag
from solidworks_mcp.adapters.solidworks.surface_faces import _null_callout

Q15 = "--q15" in sys.argv
EDGE1 = [29.683, 181.0471, 60.2345] if "--q15" in sys.argv else [28.3851, 243.9537, 16.8857]

async def main():
    sys.argv = [x for x in sys.argv if x not in ('--v2', '--q15')] + (['--v2'] if '--v2' in sys.argv else [])
    rev1, rev2, drev2 = (bool(int(v)) for v in (sys.argv[1:4] or ["0", "0", "0"]))
    a = PyWin32Adapter({}); await a.connect()
    m = _flag(a.swApp, "ActiveDoc").ActiveDoc(); a.currentModel = m
    _flag(m, "ClearSelection2", "FeatureByName", "ForceRebuild3", "GetBodies2")
    for old in []:
      if old is not None:
        m.ClearSelection2(True); _flag(old, "Select2").Select2(False, 0); _flag(m, "EditDelete").EditDelete()
    m.ClearSelection2(True)
    a._sf_select_entity(m, a._sf_pick(m, "edge", EDGE1), 1)
    a._sf_select_feature(m, "Sketch19" if Q15 else "Sketch18", 1, append=True)
    fm = _flag(m.FeatureManager, "SetNetBlendCurveData", "SetNetBlendDirectionData", "InsertNetBlend", "InsertNetBlend2")
    t2 = int(sys.argv[4]) if len(sys.argv) > 4 else 1
    s1 = -1 if rev1 else 1
    s2 = -1 if rev2 else 1
    sd = -1 if drev2 else 1
    dbase = int(sys.argv[5]) if len(sys.argv) > 5 else 0
    t1 = int(sys.argv[6]) if len(sys.argv) > 6 else 4
    print("curve data", fm.SetNetBlendCurveData(dbase, 0, t1, 0.0, s1 * 2.0, False),
          fm.SetNetBlendCurveData(dbase, 1, t2, sd * math.radians(15), s2 * 0.5, False))
    fm.SetNetBlendDirectionData(dbase, 32, 0, False, False)
    feat = (fm.InsertNetBlend2(2, 2, 0, False, 0.0001, False, True, True, True, False, -1, -1, False, -1, False, False, -1, False, -1, True, False)
            if '--v2' in sys.argv else fm.InsertNetBlend(2, 2, 0, False, 0.0001, False, True, True, True, False, -1, -1, False, -1, False, False, -1, False, -1, True))
    name = feat.Name if feat else [n for n in (f"Boundary-Surface{i}" for i in range(2, 30)) if m.FeatureByName(n) is not None][-1]
    print("built", name)
    m.ForceRebuild3(True)
    d2 = _flag(_flag(m.FeatureByName(name), "GetDefinition").GetDefinition(), "GetGuideTangencyType", "GetDraftAngle", "GetTangentLength", "GetAlignmentType")
    for i in range(2):
        print(" curve", i, "tang", d2.GetGuideTangencyType(0, i), "align", d2.GetAlignmentType(0, i),
              "draft", round(math.degrees(d2.GetDraftAngle(0, i)), 3), "len", d2.GetTangentLength(0, i))
    for b in as_list(m.GetBodies2(1, False)):
        b = _flag(b, "GetFaces", "GetBodyBox")
        if b.Name == name:
            print(b.Name, round(sum(_flag(f, "GetArea").GetArea() for f in as_list(b.GetFaces())) * 1e6, 4), [round(v * 1000, 2) for v in b.GetBodyBox()])
asyncio.run(main())
