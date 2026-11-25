"""Where a line along z through (x, y) hits the surface body: z of each hit, face area."""
import asyncio, sys
from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter
from solidworks_mcp.adapters.solidworks.com_utils import as_list
from solidworks_mcp.adapters.solidworks.weldments import _flag
from solidworks_mcp.adapters.solidworks.surface_faces import _array
async def main():
    x, y = float(sys.argv[1]) / 1000, float(sys.argv[2]) / 1000
    a = PyWin32Adapter({}); await a.connect()
    m = _flag(a.swApp, "ActiveDoc").ActiveDoc()
    for b in as_list(_flag(m, "GetBodies2").GetBodies2(1, False)):
        for f in as_list(_flag(b, "GetFaces").GetFaces()):
            f = _flag(f, "GetArea", "GetSurface", "GetBox")
            box = f.GetBox()
            if not (box[0] - 1e-4 <= x <= box[3] + 1e-4 and box[1] - 1e-4 <= y <= box[4] + 1e-4):
                continue
            s = _flag(f.GetSurface(), "IntersectCurve2")
            for z0 in (box[2], box[5]):
                pass
            # sample z through the face box and keep the points that project onto the face
            best = []
            n = 400
            for i in range(n + 1):
                z = box[2] + (box[5] - box[2]) * i / n
                r = _flag(f, "GetClosestPointOn").GetClosestPointOn(x, y, z)
                if r and abs(r[0] - x) < 2e-4 and abs(r[1] - y) < 2e-4:
                    best.append(round(r[2] * 1000, 2))
            if best:
                print(b.Name, "face area", round(f.GetArea() * 1e6, 2), "z", sorted(set(best))[:3], "...", sorted(set(best))[-3:])
asyncio.run(main())
