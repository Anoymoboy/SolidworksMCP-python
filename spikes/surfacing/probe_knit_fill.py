"""Probe: knit with marks, fill surface on an open box, offset, extend, delete face."""
from __future__ import annotations
import asyncio, traceback
from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter
from solidworks_mcp.adapters.solidworks.com_utils import as_list
from solidworks_mcp.adapters.solidworks.weldments import _flag
from probe_basic import sel, sheets, solids
from probe_select_kinds import NULL, selinfo

def bodies(m, kind=1):
    return as_list(_flag(m, "GetBodies2").GetBodies2(kind, False))

def sdata(m, mark):
    sd = _flag(m.SelectionManager, "CreateSelectData").CreateSelectData()
    sd.Mark = mark
    return sd

async def open_box(a, cap_bottom=True):
    """20x20x20 open-top box: 4 extruded sides + bottom planar."""
    assert (await a.create_part()).is_success
    await a.create_sketch("Top"); await a.add_rectangle(0, 0, 20, 20); await a.exit_sketch()
    await a.create_sketch("Top"); await a.add_rectangle(0, 0, 20, 20); await a.exit_sketch()
    m = _flag(a.currentModel, "ClearSelection2", "InsertPlanarRefSurface")
    sel(m, "Sketch1")
    fm = _flag(m.FeatureManager, "FeatureExtruRefSurface3", "InsertSewRefSurface",
               "InsertFillSurface2", "FeatureBossThicken")
    fm.FeatureExtruRefSurface3(True, False, 0, 0.0, 0, 0, 0.02, 0.0, False, False,
                               False, False, 0.0, 0.0, False, False, False, False,
                               False, False, False, False)
    if cap_bottom:
        m.ClearSelection2(True); sel(m, "Sketch2"); m.InsertPlanarRefSurface()
    m.ClearSelection2(True)
    return m, fm

def top_edges(m):
    out = []
    for b in bodies(m):
        for e in as_list(_flag(b, "GetEdges").GetEdges()):
            e = _flag(e, "GetStartVertex", "GetEndVertex")
            ps = [_flag(v, "GetPoint").GetPoint() for v in (e.GetStartVertex(), e.GetEndVertex()) if v]
            if ps and all(abs(p[1] - 0.02) < 1e-6 for p in ps):
                out.append(e)
    return out

async def main():
    a = PyWin32Adapter({}); await a.connect()
    app = a.swApp
    # knit marks
    for mark in (0, 1):
        m, fm = await open_box(a)
        for b in bodies(m):
            _flag(b, "Select2").Select2(True, sdata(m, mark))
        print("knit mark", mark, selinfo(m))
        try:
            f = fm.InsertSewRefSurface(False, False, False, 0.0001, 0.0001)
            print("  knit", f is not None, sheets(m))
        except Exception: traceback.print_exc()
    # fill the open top of the knitted box, then knit to solid
    m, fm = await open_box(a)
    for b in bodies(m):
        _flag(b, "Select2").Select2(True, sdata(m, 1))
    fm.InsertSewRefSurface(False, False, False, 0.0001, 0.0001)
    m.ClearSelection2(True)
    edges = top_edges(m)
    print("top edges", len(edges))
    for mark in (0, 1, 2):
        m.ClearSelection2(True)
        for e in edges:
            _flag(e, "Select4").Select4(True, sdata(m, mark))
        print("fill mark", mark, selinfo(m)[:2])
        try:
            # Resolutions, Options, VPatchBoundaries, VCurvatureControlType, VFaces, VConstraintCurves
            f = fm.InsertFillSurface2(1, 0, None, None, None, None)
            print("  fill", f is not None, sheets(m))
            if f is not None:
                break
        except Exception: traceback.print_exc()
    app.CloseAllDocuments(True)

if __name__ == "__main__":
    asyncio.run(main())
