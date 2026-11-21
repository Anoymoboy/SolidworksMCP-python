"""Probe: trim picks with SelectByRay along axes until one registers; knit solid via ModifyDefinition."""
from __future__ import annotations
import asyncio, traceback
from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter
from solidworks_mcp.adapters.solidworks.com_utils import as_list
from solidworks_mcp.adapters.solidworks.features import _null_callout
from solidworks_mcp.adapters.solidworks.weldments import _flag
from probe_basic import sheets, solids
from probe_trim5 import setup

def count(m):
    return _flag(m.SelectionManager, "GetSelectedObjectCount2").GetSelectedObjectCount2(-1)

def ray_pick(m, p):
    ext = _flag(m.Extension, "SelectByRay")
    for d in ((0, 1, 0), (0, -1, 0), (1, 0, 0), (-1, 0, 0), (0, 0, 1), (0, 0, -1)):
        before = count(m)
        o = [p[i] - d[i] * 0.001 for i in range(3)]
        r = ext.SelectByRay(*o, *d, 0.00005, 75, True, 0, 0)
        if count(m) > before:
            return d, r
    return None, None

def boxes(m):
    return [(b.Name, [round(v*1000) for v in _flag(b,'GetBodyBox').GetBodyBox()]) for b in as_list(_flag(m,'GetBodies2').GetBodies2(1,False))]

async def main():
    a = PyWin32Adapter({}); await a.connect(); app = a.swApp
    for remove, xx in ((False, 25), (True, 25), (False, -25)):
        m = await setup(a, "mid")
        m = _flag(m, "ClearSelection2"); m.ClearSelection2(True)
        a._sf_select_body(m, a._sf_sheet_body(m, "Surface-Extrude1"), 0)
        fm = _flag(m.FeatureManager, "PreTrimSurface", "PostTrimSurface")
        fm.PreTrimSurface(False, True, False, remove)
        d = ray_pick(m, (xx / 1000, 0, 0.01))
        f = fm.PostTrimSurface(True)
        print("trim", remove, xx, d, f is not None, boxes(m))
        app.CloseAllDocuments(True)
    # mutual: keep plane x>0 and extrude y>0
    m = await setup(a, "mid"); m = _flag(m, "ClearSelection2"); m.ClearSelection2(True)
    for n in ("Surface-Plane1", "Surface-Extrude1"):
        a._sf_select_body(m, a._sf_sheet_body(m, n), 0)
    fm = _flag(m.FeatureManager, "PreTrimSurface", "PostTrimSurface")
    fm.PreTrimSurface(True, True, False, False)
    print(ray_pick(m, (0.025, 0, 0.01)), ray_pick(m, (0, 0.015, 0.01)))
    f = fm.PostTrimSurface(True)
    print("mutual", f is not None, boxes(m), sheets(m))
    app.CloseAllDocuments(True)

    await a.create_part()
    await a.create_sketch("Top"); await a.add_rectangle(0, 0, 20, 20); await a.exit_sketch()
    await a.create_extruded_surface("Sketch1", 20, cap_ends=True)
    await a.create_planar_surface("Sketch1")
    r = await a.knit_surfaces(["Surface-Extrude1", "Surface-Plane1"], create_solid=True)
    m = _flag(a.currentModel, "FeatureByName")
    try:
        feat = _flag(m.FeatureByName(r.data["feature"]), "GetDefinition", "ModifyDefinition")
        d = _flag(feat.GetDefinition(), "AccessSelections", "ReleaseSelectionAccess")
        d.AccessSelections(m, _null_callout())
        d.UseTryToFormSolid = True
        ok = feat.ModifyDefinition(d, m, _null_callout())
        print("modify", ok, "solids", solids(m), "sheets", sheets(m))
    except Exception:
        traceback.print_exc()
    app.CloseAllDocuments(True)

if __name__ == "__main__":
    asyncio.run(main())
