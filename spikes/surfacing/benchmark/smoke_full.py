"""Live smoke of the surfacing-full-benchmark-gaps adapter methods on the active document.

usage: smoke_full.py cavity LEVEL | sketch NAME | hole X,Y,Z [X,Y,Z...] | ruled TYPE DIST PLANE ANGLE FLIP X,Y,Z...
"""
import asyncio, json, os, sys
from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter
from solidworks_mcp.adapters.solidworks.weldments import _flag

def pts(args):
    return [[float(v) for v in a.split(",")] for a in args]

async def main():
    a = PyWin32Adapter({}); await a.connect()
    a.currentModel = _flag(a.swApp, "ActiveDoc").ActiveDoc()
    cmd, args = sys.argv[1], sys.argv[2:]
    if cmd == "cavity":
        r = await a.measure_cavity_volume(float(args[0]))
    elif cmd == "sketch":
        r = await a.get_sketch_geometry(args[0])
    elif cmd == "hole":
        r = await a.delete_hole(pts(args))
    elif cmd == "ruled":
        r = await a.create_ruled_surface(pts(args[5:]), args[0], float(args[1]), args[2] or None, float(args[3]), args[4] == "1")
    print(r.status, r.error)
    out = json.dumps(r.data, indent=1) if r.data else ""
    print(out[:3000]); open(os.path.join(os.environ["TEMP"], "smoke_out.json"), "w").write(out)
asyncio.run(main())
