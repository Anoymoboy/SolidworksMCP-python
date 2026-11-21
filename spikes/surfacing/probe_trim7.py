"""Probe: trim pieces from GetPreTrimmedBodies selected with Select2; knit solid via ModifyDefinition."""
from __future__ import annotations
import asyncio, traceback
from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter
from solidworks_mcp.adapters.solidworks.com_utils import as_list
from solidworks_mcp.adapters.solidworks.weldments import _flag
from probe_select_kinds import selinfo
from probe_knit_fill import sdata
from probe_basic import sheets, solids
from probe_trim5 import setup

def on_piece(body, pt):
    for f in as_list(_flag(body, "GetFaces").GetFaces()):
        c = _flag(f, "GetClosestPointOn").GetClosestPointOn(*pt)
        if c and sum((c[i] - pt[i]) ** 2 for i in range(3)) < 1e-10:
            return True
    return False

async def main():
    a = PyWin32Adapter({}); await a.connect(); app = a.swApp
    for mode, mark, remove, xx in (("mid", 0, False, 0.025), ("mid", 0, True, 0.025), ("mid", 0, False, -0.025)):
        m = await setup(a, mode)
        m = _flag(m, "ClearSelection2")
        m.ClearSelection2(True)
        tool = a._sf_sheet_body(m, "Surface-Extrude1"); target = a._sf_sheet_body(m, "Surface-Plane1")
        a._sf_select_body(m, tool, 0)
        fm = _flag(m.FeatureManager, "PreTrimSurface", "PostTrimSurface", "GetPreTrimmedBodies")
        pre = fm.PreTrimSurface(False, True, False, remove)
        pieces = as_list(fm.GetPreTrimmedBodies(target)) + as_list(fm.GetPreTrimmedBodies(tool))
        pt = (xx, 0.0, 0.01)
        chosen = [p for p in pieces if on_piece(p, pt)]
        ok = [_flag(p, "Select2").Select2(True, sdata(m, mark)) for p in chosen]
        info = selinfo(m)
        f = fm.PostTrimSurface(True)
        print(mode, remove, xx, len(pieces), ok, f is not None, [(b.Name, [round(v*1000) for v in _flag(b,'GetBodyBox').GetBodyBox()]) for b in as_list(_flag(m,'GetBodies2').GetBodies2(1,False))])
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
        print("before", d.UseTryToFormSolid)
        from solidworks_mcp.adapters.solidworks.features import _null_callout
        print("access", d.AccessSelections(m, _null_callout()))
        d.UseTryToFormSolid = True
        print("set", d.UseTryToFormSolid)
        ok = feat.ModifyDefinition(d, m, None)
        print("modify", ok, "solids", solids(m), "sheets", sheets(m))
    except Exception:
        traceback.print_exc()
    app.CloseAllDocuments(True)

if __name__ == "__main__":
    asyncio.run(main())
