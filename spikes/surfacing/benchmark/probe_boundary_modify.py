"""Task 1.1: build the Q14 boundary plain via InsertNetBlend, then set its end
conditions through IBoundaryBossFeatureData + ModifyDefinition (AccessSelections first).

usage: probe_boundary_modify.py ARC_SKETCH [DRAFT_REVERSE 0|1]
"""
import asyncio, math, sys
from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter
from solidworks_mcp.adapters.solidworks.com_utils import as_list
from solidworks_mcp.adapters.solidworks.weldments import _flag
from solidworks_mcp.adapters.solidworks.features import _null_callout

EDGE1 = [28.3851, 243.9537, 16.8857]

def area(m, name):
    for b in as_list(_flag(m, "GetBodies2").GetBodies2(1, False)):
        if b.Name == name:
            return round(sum(_flag(f, "GetArea").GetArea() for f in as_list(_flag(b, "GetFaces").GetFaces())) * 1e6, 4)

async def main():
    arc_sketch = sys.argv[1]
    rev = "--rev" in sys.argv
    a = PyWin32Adapter({}); await a.connect()
    m = _flag(a.swApp, "ActiveDoc").ActiveDoc(); a.currentModel = m
    _flag(m, "ClearSelection2", "FeatureByName", "ForceRebuild3")
    before = {n for n, _ in a._sf_tree(m)}
    m.ClearSelection2(True)
    a._sf_select_entity(m, a._sf_pick(m, "edge", EDGE1), 1)
    a._sf_select_feature(m, arc_sketch, 1, append=True)
    fm = _flag(m.FeatureManager, "SetNetBlendCurveData", "SetNetBlendDirectionData", "InsertNetBlend", "InsertNetBlend2")
    for i in range(2):
        fm.SetNetBlendCurveData(0, i, 0, 0.0, 1.0, True)
    fm.SetNetBlendDirectionData(0, 32, 0, False, False)
    if "--v2" in sys.argv:
        fm.InsertNetBlend2(2, 2, 0, False, 0.0001, False, True, True, True, False, -1, -1, False, -1, False, False, -1, False, -1, True, False)
    else:
        fm.InsertNetBlend(2, 2, 0, False, 0.0001, False, True, True, True, False, -1, -1, False, -1, False, False, -1, False, -1, True)
    name = [n for n, _ in a._sf_tree(m) if n not in before and n.startswith("Boundary")][0]
    print("built", name, "plain area", area(m, name))
    f = _flag(m.FeatureByName(name), "GetDefinition", "ModifyDefinition")
    d = _flag(f.GetDefinition(), "AccessSelections", "SetGuideTangencyType", "SetAlignmentType", "SetDraftAngle",
              "SetTangentLength", "SetDirectionVector", "SetDraftAngleReverseDirection", "SetTangentApplyToAll",
              "GetGuideTangencyType", "GetCurvesCount")
    print("access", d.AccessSelections(m, _null_callout()), "curves", d.GetCurvesCount(0))
    d.SetGuideTangencyType(0, 0, 4); d.SetAlignmentType(0, 0, 2); d.SetDraftAngle(0, 0, 0.0)
    d.SetTangentApplyToAll(0, 0, False); d.SetTangentLength(0, 0, 2.0)
    d.SetGuideTangencyType(0, 1, 2); d.SetAlignmentType(0, 1, 1)
    d.SetDirectionVector(0, 1, m.FeatureByName("Front Plane"))
    d.SetDraftAngle(0, 1, math.radians(15)); d.SetDraftAngleReverseDirection(0, 1, rev)
    d.SetTangentApplyToAll(0, 1, False); d.SetTangentLength(0, 1, 0.5)
    print("modify", f.ModifyDefinition(d, m, _null_callout()))
    m.ForceRebuild3(True)
    print("area after", area(m, name))
asyncio.run(main())
