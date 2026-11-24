"""surfacing benchmark J1001 Q14: draw the inner handle profile (R65 / R13 / R120) on the Front Plane.

R74 centre on the centreline (x=31) at y=170; R25 lobe 38 left, R26 lobe 35 right, both
tangent inside the R74; R120 bottom arc tangent outside both lobes, centre below.
"""
import asyncio, math, sys
from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter
from solidworks_mcp.adapters.solidworks.weldments import _flag

O = (31.0, 163.0)
L = (31 - 30, 163 + math.sqrt(52**2 - 30**2))
R = (31 + 30, 163 + math.sqrt(52**2 - 30**2))
def _meet(p, rp, q, rq):  # the lower intersection of two circles
    d = math.dist(p, q)
    a = (rp**2 - rq**2 + d**2) / (2 * d)
    h = math.sqrt(rp**2 - a**2)
    mx, my = p[0] + a * (q[0] - p[0]) / d, p[1] + a * (q[1] - p[1]) / d
    ux, uy = -(q[1] - p[1]) / d, (q[0] - p[0]) / d
    pts = [(mx + h * ux, my + h * uy), (mx - h * ux, my - h * uy)]
    return min(pts, key=lambda c: c[1])
C = _meet(L, 133, R, 133)

def along(a, b, r):  # point at distance r from a toward b
    d = math.dist(a, b)
    return (a[0] + (b[0] - a[0]) * r / d, a[1] + (b[1] - a[1]) * r / d)

tl, tr = along(O, L, 65), along(O, R, 65)      # top arc / lobes
bl, br = along(C, L, 120), along(C, R, 120)    # bottom arc / lobes
print("O", O, "L", L, "R", R, "C", C)
print("tl", tl, "tr", tr, "bl", bl, "br", br)

async def main():
    a = PyWin32Adapter({}); await a.connect()
    m = _flag(a.swApp, "ActiveDoc").ActiveDoc()
    _flag(m, "FeatureByName", "ClearSelection2")
    m.ClearSelection2(True)
    _flag(m.FeatureByName("Front Plane"), "Select2").Select2(False, 0)
    sm = _flag(m.SketchManager, "InsertSketch", "CreateArc", "AddToDB")
    sm.InsertSketch(True)
    sm.AddToDB = True
    k = 0.001
    def arc(c, p, q, d):
        return sm.CreateArc(c[0]*k, c[1]*k, 0, p[0]*k, p[1]*k, 0, q[0]*k, q[1]*k, 0, d)
    if "--bottom-only" in sys.argv:
        ok = [arc(C, bl, br, -1) is not None]
    else:
        ok = [arc(O, tr, tl, 1) is not None]      # top: right -> left, CCW over the top
    if "--top-only" not in sys.argv and "--bottom-only" not in sys.argv:
        ok += [arc(L, tl, bl, 1) is not None,      # left lobe: top -> bottom, CCW around the left
               arc(C, bl, br, -1) is not None,     # bottom: left -> right, CW over its top
               arc(R, br, tr, 1) is not None]      # right lobe: bottom -> top, CCW around the right
    sm.AddToDB = False
    print("arcs", ok)
    sm.InsertSketch(True)
    print("sketch", _flag(m, "GetActiveSketch2").GetActiveSketch2() is None)
asyncio.run(main())
