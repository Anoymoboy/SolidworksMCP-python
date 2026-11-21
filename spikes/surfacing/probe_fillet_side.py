"""Probe: face fillet side via ReverseFaceNormal (DISPID 53, property put with an index)."""
from __future__ import annotations
import asyncio
from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter
from solidworks_mcp.adapters.solidworks.weldments import _flag, _dispatch_array
from probe_basic import sheets
from probe_phase3 import boxes

async def main():
    a = PyWin32Adapter({}); await a.connect(); app = a.swApp
    for r1, r2 in ((False, False), (True, False), (False, True), (True, True)):
        await a.create_part()
        await a.create_sketch("Top"); await a.add_rectangle(0, -20, 40, 20); await a.exit_sketch()
        await a.create_sketch("Front"); await a.add_line(30, 0, 30, 30); await a.exit_sketch()
        await a.create_planar_surface("Sketch1"); await a.create_extruded_surface("Sketch2", 40, "mid_plane")
        m = a.currentModel
        fm = _flag(m.FeatureManager, "CreateDefinition", "CreateFeature")
        d = _flag(fm.CreateDefinition(1), "Initialize", "SetFaces")
        d.Initialize(2)
        d.SetFaces(1, _dispatch_array([a._sf_pick(m, "face", [10, 0, 10])]))
        d.SetFaces(2, _dispatch_array([a._sf_pick(m, "face", [30, 15, 10])]))
        d.ConicTypeForCrossSectionProfile = 0; d.DefaultRadius = 0.005; d.TrimAndAttachSurfaces = False
        f = _flag(fm.CreateFeature(d), "GetDefinition", "ModifyDefinition")
        from solidworks_mcp.adapters.solidworks.features import _null_callout
        e = _flag(f.GetDefinition(), "AccessSelections")
        e.AccessSelections(m, _null_callout())
        for which, val in ((1, r1), (2, r2)):
            e._oleobj_.InvokeTypes(53, 0, 4, (24, 0), ((3, 1), (11, 1)), which, val)
        got = [e._oleobj_.InvokeTypes(53, 0, 2, (11, 0), ((3, 1),), w) for w in (1, 2)]
        got.append(f.ModifyDefinition(e, m, _null_callout()))
        print("side", r1, r2, got, f is not None, sheets(m), boxes(m, 1))
        app.CloseAllDocuments(True)

if __name__ == "__main__":
    asyncio.run(main())
