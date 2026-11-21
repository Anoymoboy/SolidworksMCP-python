"""Smoke: phase 1 adapter methods on live SolidWorks.

    $env:PYTHONPATH = "src"
    .venv/Scripts/python.exe spikes/surfacing/smoke_phase1.py
"""

from __future__ import annotations

import asyncio

from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter


def show(label, result):
    data = result.data if result.is_success else result.error
    if isinstance(data, dict):
        data = {
            k: v
            for k, v in data.items()
            if k in ("feature", "feature_type", "new_surface_bodies", "height_mm", "pitch_mm", "revolutions", "count", "total_area_mm2")
        }
    print(f"{label}: {'OK' if result.is_success else 'ERR'} {data}")


async def main() -> None:
    a = PyWin32Adapter({})
    await a.connect()
    app = a.swApp

    await a.create_part()
    await a.create_sketch("Front")
    await a.add_arc(0, 0, -40, 0, 40, 0)
    await a.exit_sketch()
    show("extrude blind 50", await a.create_extruded_surface("Sketch1", 50))
    await a.create_sketch("Right")
    await a.add_line(-100, 0, -100, 30)
    await a.exit_sketch()
    show("extrude mid 40", await a.create_extruded_surface("Sketch2", 40, "mid_plane"))
    await a.create_sketch("Right")
    await a.add_line(100, 0, 100, 30)
    await a.exit_sketch()
    show("extrude both 20+10", await a.create_extruded_surface("Sketch3", 20, depth2_mm=10))
    show("open sketch planar", await a.create_planar_surface("Sketch3"))
    show("list", await a.list_surface_bodies())
    app.CloseAllDocuments(True)

    await a.create_part()
    await a.create_sketch("Front")
    await a.add_centerline(0, -10, 0, 50)
    await a.add_line(20, 0, 30, 30)
    await a.exit_sketch()
    show("revolve 360", await a.create_revolved_surface("Sketch1"))
    await a.create_sketch("Top")
    await a.add_rectangle(50, 50, 90, 80)
    await a.exit_sketch()
    show("planar", await a.create_planar_surface("Sketch2"))
    show("planar from edges", await a.create_planar_surface(edge_points_mm=[[20, 0, 0]]))
    app.CloseAllDocuments(True)

    await a.create_part()
    await a.create_sketch("Top")
    await a.add_line(0, 0, 0, -60)
    await a.exit_sketch()
    await a.create_sketch("Front")
    await a.add_arc(0, 0, -10, 0, 10, 0)
    await a.exit_sketch()
    show("sweep", await a.create_swept_surface("Sketch2", "Sketch1"))
    app.CloseAllDocuments(True)

    await a.create_part()
    await a.create_3d_sketch()
    show("spline 3d", await a.add_spline([{"x": 0, "y": 0, "z": 0}, {"x": 25, "y": 10, "z": 0}, {"x": 50, "y": 0, "z": 0}]))
    await a.exit_sketch()
    await a.create_3d_sketch()
    await a.add_spline([{"x": 0, "y": 0, "z": 50}, {"x": 25, "y": -10, "z": 50}, {"x": 50, "y": 0, "z": 50}])
    await a.exit_sketch()
    show("boundary", await a.create_boundary_surface(["3DSketch1", "3DSketch2"]))
    show("loft", await a.create_lofted_surface(["3DSketch1", "3DSketch2"]))
    show("curve xyz", await a.create_curve_through_points([[0, 0, 0], [20, 30, 10], [40, 0, 20], [60, 30, 30]]))
    await a.create_3d_sketch()
    await a.add_spline([{"x": 0, "y": 0, "z": 0}, {"x": 30, "y": 20, "z": 5}, {"x": 60, "y": 0, "z": 10}, {"x": 30, "y": -20, "z": 5}], closed=True)
    await a.exit_sketch()
    await a.create_3d_sketch()
    await a.add_3d_line([0, 0, 100], [50, 0, 100])
    await a.add_3d_line([50, 0, 100], [50, 40, 120])
    await a.exit_sketch()
    show("composite", await a.create_composite_curve(["3DSketch4"]))
    await a.create_sketch("Top")
    await a.add_circle(0, 0, 10)
    await a.exit_sketch()
    show("helix", await a.create_helix("Sketch1", "height_and_pitch", height_mm=50, pitch_mm=10))
    await a.create_sketch("Top")
    await a.add_line(0, 0, 50, -50)
    await a.exit_sketch()
    await a.create_sketch("Front")
    await a.add_arc(25, -40, 0, 0, 50, 0)
    await a.exit_sketch()
    show("projected", await a.create_projected_curve("Sketch2", onto_sketch="Sketch3"))
    show("missing sketch", await a.create_extruded_surface("Sketch99", 10))
    show("list", await a.list_surface_bodies())
    app.CloseAllDocuments(True)


if __name__ == "__main__":
    asyncio.run(main())
