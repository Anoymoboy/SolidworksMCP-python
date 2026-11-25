"""Task 1.1: read a boundary surface's per-curve settings; optionally try ModifyDefinition.

usage: probe_boundary_read.py DOC FEATURE [modify]
"""
import asyncio, math, sys
from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter
from solidworks_mcp.adapters.solidworks.weldments import _flag
from solidworks_mcp.adapters.solidworks.features import _null_callout

GETTERS = ["GetGuideTangencyType", "GetAlignmentType", "GetDraftAngle", "GetTangentLength",
           "GetTangentDirectionReversed", "GetDraftAngleReverseDirection", "GetTangentInfluence",
           "GetCurvesCount", "GetTangentApplyToAll", "GetDirectionVector"]

async def main():
    doc, name = sys.argv[1], sys.argv[2]
    a = PyWin32Adapter({}); await a.connect()
    app = _flag(a.swApp, "ActivateDoc3")
    pass
    m = _flag(app, "ActiveDoc").ActiveDoc()
    f = _flag(_flag(m, "FeatureByName").FeatureByName(name), "GetDefinition", "ModifyDefinition")
    d = f.GetDefinition()
    _flag(d, *GETTERS, "AccessSelections", "ReleaseSelectionAccess", "SetTangentLength")
    print("type name", _flag(f, "GetTypeName2").GetTypeName2(), "access first:", d.AccessSelections(m, _null_callout()) if "access" in sys.argv else "no")
    for direction in (0, 1):
        n = d.GetCurvesCount(direction)
        for i in range(n):
            row = []
            for g in GETTERS[:7]:
                try:
                    row.append((g[3:], d.__getattr__(g)(direction, i) if False else getattr(d, g)(direction, i)))
                except Exception as e:
                    row.append((g[3:], f"err {e}"))
            print("dir", direction, "curve", i, row)
    if "modify" in sys.argv:
        print("access", d.AccessSelections(m, _null_callout()))
        d.SetTangentLength(0, 0, 1.5)
        print("modify (flagged, null callout):", f.ModifyDefinition(d, m, _null_callout()))
        f2 = m.FeatureByName(name)
        d2 = f2.GetDefinition()
        print("access unflagged:", d2.AccessSelections(m, None))
        d2.SetTangentLength(0, 0, 1.5)
        print("modify (unflagged, None):", f2.ModifyDefinition(d2, m, None))
asyncio.run(main())
