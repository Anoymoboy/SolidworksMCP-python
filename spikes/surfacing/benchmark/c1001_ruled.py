"""Surfacing benchmark C1001 Q9: tapered-to-vector ruled surface on the cockpit rim edge.

usage: c1001_ruled.py EDGE_MARK PLANE_MARK FLIP_PULL FLIP_DIR  (PLANE_MARK -1 = vector input)
"""
import asyncio, math, sys
from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter
from solidworks_mcp.adapters.solidworks.com_utils import as_list
from solidworks_mcp.adapters.solidworks.weldments import _flag

RIM = [169.3188, 247.5004, 1.6803]

async def main():
    em, pm, fp, fd, ty = (int(v) for v in sys.argv[1:6])
    a = PyWin32Adapter({}); await a.connect()
    m = _flag(a.swApp, "ActiveDoc").ActiveDoc(); a.currentModel = m
    _flag(m, "ClearSelection2", "ForceRebuild3", "GetBodies2", "FeatureByName")
    m.ClearSelection2(True)
    a._sf_select_entity(m, a._sf_pick(m, "edge", RIM), em)
    if pm >= 0:
        plane = _flag(m.FeatureByName("Top Plane"), "Select2")
        print("plane selected", plane.Select2(True, pm))
    fm = _flag(m.FeatureManager, "InsertRuledSurfaceFromEdge2")
    feat = fm.InsertRuledSurfaceFromEdge2(ty, 0.07, bool(fp), bool(fd), False, float(sys.argv[6]) if len(sys.argv) > 6 else math.radians(30),
                                          pm < 0, 0.0, 1.0, 0.0, False)
    name = feat.Name if feat else None
    print("feature:", name, "in tree:", m.FeatureByName(name) is not None if name else None)
    for b in as_list(m.GetBodies2(1, False)):
        b = _flag(b, "GetFaces", "GetBodyBox")
        area = sum(_flag(f, "GetArea").GetArea() for f in as_list(b.GetFaces())) * 1e6
        print(b.Name, round(area, 4), [round(v * 1000, 2) for v in b.GetBodyBox()])
asyncio.run(main())
