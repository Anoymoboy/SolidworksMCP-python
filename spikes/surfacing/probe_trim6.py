"""Probe: trim picks with SelectByRay along the face normal (default view); knit solid via feature data."""
from __future__ import annotations
import asyncio
from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter
from solidworks_mcp.adapters.solidworks.weldments import _flag
from probe_select_kinds import selinfo
from probe_basic import sheets, solids
from probe_trim5 import setup

async def main():
    a = PyWin32Adapter({}); await a.connect(); app = a.swApp
    for mode in ("mid", "through"):
        m = await setup(a, mode)
        m = _flag(m, "ClearSelection2", "FeatureByName", "ForceRebuild3")
        face = a._sf_pick(m, "face", [25, 0, 10])
        surf = _flag(_flag(face, "GetSurface").GetSurface(), "EvaluateAtPoint")
        ev = list(surf.EvaluateAtPoint(0.025, 0, 0.01))
        n = ev[3:6]
        print("normal", [round(v, 3) for v in n])
        m.ClearSelection2(True)
        a._sf_select_body(m, a._sf_sheet_body(m, "Surface-Extrude1"), 0)
        fm = _flag(m.FeatureManager, "PreTrimSurface", "PostTrimSurface")
        pre = fm.PreTrimSurface(False, True, False, False)
        ext = _flag(m.Extension, "SelectByRay")
        p = (0.025, 0.0, 0.01)
        ok = ext.SelectByRay(p[0] + n[0] * 0.001, p[1] + n[1] * 0.001, p[2] + n[2] * 0.001, -n[0], -n[1], -n[2], 0.0005, 75, True, 0, 0)
        info = selinfo(m)
        f = fm.PostTrimSurface(True)
        print(mode, pre, ok, info, f is not None, sheets(m))
        app.CloseAllDocuments(True)

    await a.create_part()
    await a.create_sketch("Top"); await a.add_rectangle(0, 0, 20, 20); await a.exit_sketch()
    await a.create_extruded_surface("Sketch1", 20, cap_ends=True)
    await a.create_planar_surface("Sketch1")
    r = await a.knit_surfaces(["Surface-Extrude1", "Surface-Plane1"], create_solid=True)
    m = _flag(a.currentModel, "FeatureByName")
    feat = _flag(m.FeatureByName(r.data["feature"]), "GetDefinition", "ModifyDefinition")
    d = _flag(feat.GetDefinition(), "AccessSelections", "ReleaseSelectionAccess")
    print("data solid?", d.UseTryToFormSolid, d.UseMergeEntities, d.KnitTolerance)
    d.AccessSelections(m, None)
    d.UseTryToFormSolid = True
    ok = feat.ModifyDefinition(d, m, None)
    print("modify", ok, "solids", solids(m), "sheets", sheets(m))
    app.CloseAllDocuments(True)

if __name__ == "__main__":
    asyncio.run(main())
