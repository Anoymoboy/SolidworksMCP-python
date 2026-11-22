"""surfacing benchmark sample Q1: side surface swept under the imported surface's edge, 3° from vertical.

Path: the footprint on the Top plane, traced from Sketch123's picture (outermost
outline pixels, mapped with GetPointOnSketchFromPixel). Profile: a line in a
plane parallel to YZ at the back end, from the edge's end down to the Top plane
3° outward. Guide: the imported surface's side edge. Also integrates the ruled
surface edge -> (x, 0, z + y tan 3°) numerically as a check. Nothing is saved.
"""
from __future__ import annotations
import asyncio, math, sys
from PIL import Image
from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter
from solidworks_mcp.adapters.solidworks.com_utils import as_list
from solidworks_mcp.adapters.solidworks.weldments import _flag

PIC = sys.argv[1]
TAN3 = math.tan(math.radians(3))

def footprint_from_picture():
    im = Image.open(PIC).convert("RGB"); W, H = im.size; px = im.load()
    sx = (128.483 + 4.056) / 1194.0; sy = (6.607 + 40.126) / 421.0
    pts = []
    for c in range(105, 1091):
        for r in range(H - 1, 0, -1):
            if sum(px[c, r]) < 600:
                pts.append((-4.056 + c * sx, -(6.607 - r * sy))); break
    return pts

async def main():
    a = PyWin32Adapter({}); await a.connect()
    m = _flag(a.swApp, "ActiveDoc").ActiveDoc(); a.currentModel = m
    body = as_list(_flag(m, "GetBodies2").GetBodies2(1, False))[0]
    edges = as_list(_flag(body, "GetEdges").GetEdges())
    edge = edges[2]
    e = _flag(edge, "GetCurve", "GetCurveParams3")
    c = _flag(e.GetCurve(), "Evaluate2"); p = e.GetCurveParams3()
    n = 4000
    top = [[v * 1000 for v in c.Evaluate2(p.UMinValue + (p.UMaxValue - p.UMinValue) * k / n, 0)[:3]] for k in range(n + 1)]
    bot = [[x, 0.0, z + y * TAN3] for x, y, z in top]
    # ruled area: sum of quads split into triangles
    def tri(a_, b_, c_):
        u = [b_[i] - a_[i] for i in range(3)]; v = [c_[i] - a_[i] for i in range(3)]
        cr = [u[1]*v[2]-u[2]*v[1], u[2]*v[0]-u[0]*v[2], u[0]*v[1]-u[1]*v[0]]
        return 0.5 * math.sqrt(sum(q*q for q in cr))
    area = sum(tri(top[k], bot[k], bot[k+1]) + tri(top[k], bot[k+1], top[k+1]) for k in range(n))
    print("numeric ruled area (profile parallel to YZ, 3 deg):", round(area, 3))
    # compare the picture trace to the analytic footprint
    trace = footprint_from_picture()
    worst = 0
    for x, zf in trace[::25]:
        k = min(range(len(bot)), key=lambda i: abs(bot[i][0] - x))
        worst = max(worst, abs(bot[k][2] - zf))
    print("picture vs analytic footprint, worst gap mm:", round(worst, 3))
    print("ends:", [round(v, 3) for v in bot[0]], [round(v, 3) for v in bot[-1]])
    return top, bot

if __name__ == "__main__" and len(sys.argv) == 2:
    asyncio.run(main())


async def build():
    a = PyWin32Adapter({}); await a.connect()
    m = _flag(a.swApp, "ActiveDoc").ActiveDoc(); a.currentModel = m
    top, bot = await main()
    # path: footprint as a spline in the Top-plane sketch (sketch y = -z)
    pts = [bot[int(i * (len(bot) - 1) / 40)] for i in range(41)]
    await a.create_sketch("Top")
    r = await a.add_spline([{"x": x, "y": -z} for x, _, z in pts])
    print("path spline", r.is_success, r.error)
    await a.exit_sketch()
    path = a._last_sketch_name
    # profile: line parallel to YZ at the back end, 3 deg out from vertical
    await a.create_3d_sketch()
    await a.add_3d_line(top[-1], bot[-1])
    await a.exit_sketch()
    profile = a._last_sketch_name
    print("path", path, "profile", profile)
    m = _flag(m, "ClearSelection2"); m.ClearSelection2(True)
    a._sf_select_feature(m, profile, 1, append=False)
    a._sf_select_feature(m, path, 4)
    body = as_list(_flag(m, "GetBodies2").GetBodies2(1, False))[0]
    edge = as_list(_flag(body, "GetEdges").GetEdges())[2]
    a._sf_select_entity(m, edge, 2)
    for twist in (1, 0):
        fm = _flag(m.FeatureManager, "InsertSweepSurface3")
        f = fm.InsertSweepSurface3(False, twist, False, False, 0, 0, 0, True, True, 0.0, True, False, 0.0, 0)
        print("twist", twist, f is not None, a._sf_surface_bodies(m))
        if f is not None:
            break

if __name__ == "__main__" and len(sys.argv) > 2:
    asyncio.run(build())
