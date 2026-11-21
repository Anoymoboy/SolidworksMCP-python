"""Smoke: phase 3 adapter methods on live SolidWorks."""
from __future__ import annotations
import asyncio
from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter
from solidworks_mcp.adapters.base import ExtrusionParameters

def show(label, r):
    if r.is_success:
        d = r.data
        print(f"{label}: OK {d['feature']} sheets={[(b['name'], b['area_mm2'], b['face_count']) for b in d['surface_bodies']]} solids={d['solid_bodies']}")
    else:
        print(f"{label}: ERR {r.error}")

async def block(a):
    await a.create_part()
    await a.create_sketch("Top"); await a.add_rectangle(0, 0, 40, 30); await a.exit_sketch()
    await a.create_extrusion(ExtrusionParameters(depth=20))

async def main():
    a = PyWin32Adapter({}); await a.connect(); app = a.swApp
    await block(a); show("offset +5", await a.move_face([[20, 20, -15]], "offset", 5)); app.CloseAllDocuments(True)
    await block(a); show("offset -5", await a.move_face([[20, 20, -15]], "offset", -5)); app.CloseAllDocuments(True)
    await block(a); show("translate", await a.move_face([[40, 10, -15]], "translate", translate_mm=[5, 0, 0])); app.CloseAllDocuments(True)
    await block(a); show("rotate", await a.move_face([[40, 10, -15]], "rotate", origin_mm=[40, 0, 0], angles_deg=[0, 0, 10])); app.CloseAllDocuments(True)
    for mode in ("delete", "delete_and_patch", "delete_and_fill"):
        await block(a); show(f"delete {mode}", await a.delete_face([[20, 20, -15]], mode)); app.CloseAllDocuments(True)
    # edge fillet on an L surface
    await a.create_part()
    await a.create_sketch("Front"); await a.add_line(0, 0, 40, 0); await a.add_line(40, 0, 40, 30); await a.exit_sketch()
    await a.create_extruded_surface("Sketch1", 30)
    show("edge fillet", await a.add_surface_fillet(5, edge_points_mm=[[40, 0, 15]])); app.CloseAllDocuments(True)
    for side in (None, [25, 3, 0], [35, 3, 0]):
        await a.create_part()
        await a.create_sketch("Top"); await a.add_rectangle(0, -20, 40, 20); await a.exit_sketch()
        await a.create_sketch("Front"); await a.add_line(30, 0, 30, 30); await a.exit_sketch()
        await a.create_planar_surface("Sketch1"); await a.create_extruded_surface("Sketch2", 40, "mid_plane")
        r = await a.add_surface_fillet(5, face1_points_mm=[[10, 0, 10]], face2_points_mm=[[30, 15, 10]], side_point_mm=side)
        show(f"face fillet side={side}", r)
        if r.is_success:
            print("   box", a._sf_bodies(a.currentModel, 1)[0].GetBodyBox() if False else "")
        app.CloseAllDocuments(True)
    await block(a)
    await a.create_sketch("Front"); await a.add_line(-10, 10, 50, 10); await a.exit_sketch()
    await a.create_extruded_surface("Sketch2", 60, "mid_plane")
    show("cut", await a.cut_with_surface("Surface-Extrude1"))
    app.CloseAllDocuments(True)

asyncio.run(main())
