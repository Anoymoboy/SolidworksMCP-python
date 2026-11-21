"""Probe: closed spline (first point repeated), composite from connected sketches, helix by pitch+revs,
open-edge count via GetTwoAdjacentFaces2, body names."""
from __future__ import annotations
import asyncio, traceback
from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter
from solidworks_mcp.adapters.solidworks.com_utils import as_list
from solidworks_mcp.adapters.solidworks.weldments import _flag
from probe_basic import sel, sheets
from probe_boundary_curves import dbl
from probe_fillet_curves import tree

async def main():
    a = PyWin32Adapter({}); await a.connect(); app = a.swApp
    assert (await a.create_part()).is_success
    await a.create_3d_sketch()
    mgr = _flag(a.currentSketchManager, "CreateSpline2")
    pts = [(0, 0, 0), (30, 20, 5), (60, 0, 10), (30, -20, 5), (0, 0, 0)]
    seg = _flag(mgr.CreateSpline2(dbl([c / 1000 for p in pts for c in p]), False), "GetLength", "GetName")
    print("closed spline", seg.GetName(), seg.GetLength() * 1000)
    await a.exit_sketch()
    m = _flag(a.currentModel, "ClearSelection2", "InsertPlanarRefSurface", "InsertCompositeCurve", "InsertHelix")
    # composite: two connected 3D-sketch lines in two sketches
    await a.create_3d_sketch(); await a.add_3d_line([0, 0, 0], [50, 0, 0]); await a.exit_sketch()
    await a.create_3d_sketch(); await a.add_3d_line([50, 0, 0], [50, 40, 20]); await a.exit_sketch()
    m.ClearSelection2(True); sel(m, "3DSketch2"); sel(m, "3DSketch3", 0, True)
    try:
        r = m.InsertCompositeCurve(); print("composite sketches", r, tree(m)[-1])
    except Exception: traceback.print_exc()
    # helix
    await a.create_sketch("Top"); await a.add_circle(0, 0, 10); await a.exit_sketch()
    m.ClearSelection2(True); sel(m, "Sketch1")
    for args in ((False, False, False, False, 0, 0.0, 0.01, 5.0, 0.0, 0.0),):
        try:
            r = m.InsertHelix(*args); print("helix pitch+rev", r, tree(m)[-1])
        except Exception: traceback.print_exc()
    # open edges on a planar square
    await a.create_sketch("Front"); await a.add_rectangle(0, 0, 40, 30); await a.exit_sketch()
    m.ClearSelection2(True); sel(m, "Sketch2"); m.InsertPlanarRefSurface()
    b = as_list(_flag(m, "GetBodies2").GetBodies2(1, False))[0]
    print("body name", b.Name)
    for e in as_list(_flag(b, "GetEdges").GetEdges()):
        e = _flag(e, "GetTwoAdjacentFaces2")
        try:
            print(" adj", e.GetTwoAdjacentFaces2())
        except Exception as ex: print(" adj err", ex)
        break
    app.CloseAllDocuments(True)

if __name__ == "__main__":
    asyncio.run(main())
