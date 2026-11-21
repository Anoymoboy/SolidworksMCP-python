"""Smoke: phase 2 adapter methods on live SolidWorks.

    $env:PYTHONPATH = "src"
    .venv/Scripts/python.exe spikes/surfacing/smoke_phase2.py
"""

from __future__ import annotations

import asyncio

from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter


def show(label, result):
    if result.is_success:
        d = result.data
        print(f"{label}: OK {d['feature']} new={d['new_surface_bodies']} solids={d['solid_bodies']}")
    else:
        print(f"{label}: ERR {result.error}")


async def box(a, top=False):
    """20 mm open box: four extruded sides + planar bottom (+ top)."""
    await a.create_part()
    await a.create_sketch("Top")
    await a.add_rectangle(0, 0, 20, 20)
    await a.exit_sketch()
    await a.create_extruded_surface("Sketch1", 20)
    await a.create_planar_surface("Sketch1")


async def main() -> None:
    a = PyWin32Adapter({})
    await a.connect()
    app = a.swApp

    await box(a)
    show("knit open box", await a.knit_surfaces(["Surface-Extrude1", "Surface-Plane1"]))
    show("fill top", await a.create_filled_surface([[10, 20, 0], [20, 20, -10], [10, 20, -20], [0, 20, -10]]))
    show("knit to solid", await a.knit_surfaces(["Surface-Knit1", "Surface-Fill1"], create_solid=True))
    app.CloseAllDocuments(True)

    await a.create_part()
    await a.create_sketch("Front")
    await a.add_arc(0, 0, -40, 0, 40, 0)
    await a.exit_sketch()
    await a.create_extruded_surface("Sketch1", 50)
    show("thicken 2 side1", await a.thicken_surface("Surface-Extrude1", 2))
    app.CloseAllDocuments(True)

    for keep in (True, False):
        await a.create_part()
        await a.create_sketch("Top")
        await a.add_rectangle(-50, -50, 50, 50)
        await a.exit_sketch()
        await a.create_sketch("Front")
        await a.add_line(0, -30, 0, 30)
        await a.exit_sketch()
        await a.create_planar_surface("Sketch1")
        await a.create_extruded_surface("Sketch2", 60, "mid_plane")
        show(f"trim keep={keep}", await a.trim_surface([[25, 0, 10]], trim_tool="Surface-Extrude1", keep_pieces=keep))
        app.CloseAllDocuments(True)

    await a.create_part()
    await a.create_sketch("Top")
    await a.add_rectangle(-50, -50, 50, 50)
    await a.exit_sketch()
    await a.create_planar_surface("Sketch1")
    show("trim by plane", await a.trim_surface([[25, 0, 10]], trim_tool="Right Plane"))
    show("off-surface pick", await a.trim_surface([[25, 5, 10]], trim_tool="Right Plane"))
    show("untrim", await a.untrim_surface([25, 0, 10]))
    app.CloseAllDocuments(True)

    await a.create_part()
    await a.create_sketch("Top")
    await a.add_rectangle(0, 0, 40, 30)
    await a.exit_sketch()
    await a.create_planar_surface("Sketch1")
    show("extend edge 10", await a.extend_surface(10, edge_points_mm=[[40, 0, -15]]))
    show("offset 5", await a.offset_surface([[20, 0, -15]], 5))
    show("mutual (needs 2)", await a.trim_surface([[0, 0, 0]], mutual_surfaces=["Surface-Extend1"]))
    app.CloseAllDocuments(True)

    await a.create_part()
    await a.create_sketch("Top")
    await a.add_rectangle(-50, -50, 50, 50)
    await a.exit_sketch()
    await a.create_sketch("Front")
    await a.add_line(0, -30, 0, 30)
    await a.exit_sketch()
    await a.create_planar_surface("Sketch1")
    await a.create_extruded_surface("Sketch2", 60, "mid_plane")
    show("mutual trim", await a.trim_surface([[25, 0, 10], [0, 15, 10]], mutual_surfaces=["Surface-Plane1", "Surface-Extrude1"]))
    app.CloseAllDocuments(True)


if __name__ == "__main__":
    asyncio.run(main())
