"""Rebuild the live test's guided-sweep geometry and print each sweep's edges (vertex ends)."""
import asyncio, math
from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter
from solidworks_mcp.adapters.solidworks.weldments import _flag

def floor(x): return [x, 0.0, 44 + 5 * math.sin(math.pi * x / 80)]
def guide(x, lift=0.0):
    p, s = floor(x), 10 + 15 * x / 80
    return [p[0], s + lift, p[2] - 0.4 * s]

async def main():
    a = PyWin32Adapter({}); await a.connect()
    await a.create_part()
    xs = [80 * i / 16 for i in range(17)]
    await a.create_sketch("Top"); await a.add_spline([{"x": x, "y": -floor(x)[2]} for x in xs]); await a.exit_sketch()
    path = a._last_sketch_name
    await a.create_3d_sketch(); await a.add_spline([dict(zip("xyz", guide(x))) for x in xs]); await a.exit_sketch()
    g = a._last_sketch_name
    # Right plane: sketch (u, v) is part (0, v, -u)
    f0, g0 = floor(0), guide(0)
    await a.create_sketch("Right"); await a.add_line(-f0[2], f0[1], -g0[2], g0[1]); await a.exit_sketch()
    prof = a._last_sketch_name
    for orient in ("keep_normal_constant", "follow_path", "follow_path_and_first_guide"):
        r = await a.create_swept_surface(prof, path, [g], None, orient)
        print(orient, r.is_success, r.error, r.data and r.data["new_surface_bodies"])
    r = await a.list_edges(open_only=True)
    for e in r.data["edges"]:
        print("  ", e["body"], e["start_mm"], e["end_mm"], round(e["length_mm"], 2))
asyncio.run(main())
