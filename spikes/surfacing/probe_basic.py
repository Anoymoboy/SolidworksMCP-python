"""Probe: extruded, revolved, planar, swept and lofted surfaces; knit; thicken.

    $env:PYTHONPATH = "src"
    .venv/Scripts/python.exe spikes/surfacing/probe_basic.py
"""

from __future__ import annotations

import asyncio
import math
import traceback

from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter
from solidworks_mcp.adapters.solidworks.com_utils import as_list
from solidworks_mcp.adapters.solidworks.weldments import _flag


def sheets(model):
    out = []
    for b in as_list(_flag(model, "GetBodies2").GetBodies2(1, False)):
        b = _flag(b, "GetFaces")
        area = sum(_flag(f, "GetArea").GetArea() for f in as_list(b.GetFaces()))
        out.append((b.Name, len(as_list(b.GetFaces())), round(area * 1e6, 3)))
    return out


def solids(model):
    out = []
    for b in as_list(_flag(model, "GetBodies2").GetBodies2(0, False)):
        b = _flag(b, "GetMassProperties")
        mp = b.GetMassProperties(1.0)
        out.append((b.Name, round(mp[3] * 1e9, 3)))
    return out


def sel(model, name, mark=0, append=False):
    f = _flag(model, "FeatureByName").FeatureByName(name)
    assert f is not None, name
    return _flag(f, "Select2").Select2(append, mark)


async def step(label, coro):
    try:
        r = await coro
        print(label, "->", r)
    except Exception:
        traceback.print_exc()


async def main() -> None:
    a = PyWin32Adapter({})
    await a.connect()

    # 1. Extruded surface from an open arc, 50 mm blind.
    assert (await a.create_part()).is_success
    m = a.currentModel
    await a.create_sketch("Front")
    await a.add_arc(0, 0, -40, 0, 40, 0)
    await a.exit_sketch()
    m = _flag(a.currentModel, "ClearSelection2")
    m.ClearSelection2(True)
    sel(m, "Sketch1")
    fm = _flag(m.FeatureManager, "FeatureExtruRefSurface3")
    try:
        f = fm.FeatureExtruRefSurface3(
            True, False, 0, 0.0, 0, 0, 0.05, 0.0, False, False, False, False,
            0.0, 0.0, False, False, False, False, False, False, False, False)
        print("extrude surface", f is not None, sheets(m))
    except Exception:
        traceback.print_exc()

    # 2. Thicken it 2 mm (direction 0 = side 1).
    m.ClearSelection2(True)
    print("extrude feature names", [n for n in ("Surface-Extrude1",) if m.FeatureByName(n)])
    sel(m, "Surface-Extrude1")
    fm2 = _flag(m.FeatureManager, "FeatureBossThicken")
    try:
        f = fm2.FeatureBossThicken(0.002, 0, 0, False, True, True, True)
        print("thicken", f is not None, solids(m), sheets(m))
    except Exception:
        traceback.print_exc()

    # 3. Revolved surface: a line revolved about a centerline (cylinder r=20 h=30).
    assert (await a.create_part()).is_success
    await a.create_sketch("Front")
    await a.add_centerline(0, -10, 0, 50)
    await a.add_line(20, 0, 30, 30)
    await a.exit_sketch()
    m = _flag(a.currentModel, "ClearSelection2")
    m.ClearSelection2(True)
    sel(m, "Sketch1")
    fm = _flag(m.FeatureManager, "InsertRevolvedRefSurface")
    try:
        f = fm.InsertRevolvedRefSurface(2 * math.pi, False, 0.0, 0)
        print("revolve surface", f is not None, sheets(m))
    except Exception:
        traceback.print_exc()

    # 4. Planar surface from a closed rectangle (on IModelDoc2).
    assert (await a.create_part()).is_success
    await a.create_sketch("Top")
    await a.add_rectangle(0, 0, 40, 30)
    await a.exit_sketch()
    m = _flag(a.currentModel, "ClearSelection2", "InsertPlanarRefSurface")
    m.ClearSelection2(True)
    sel(m, "Sketch1")
    try:
        r = m.InsertPlanarRefSurface()
        print("planar", r, sheets(m))
    except Exception:
        traceback.print_exc()
    fm = _flag(m.FeatureManager, "InsertPlanarRefSurface")
    print("fm has InsertPlanarRefSurface?", hasattr(m.FeatureManager, "InsertPlanarRefSurface"))

    # 5. Swept surface: open arc profile on Front swept along a line on Top.
    assert (await a.create_part()).is_success
    await a.create_sketch("Top")
    await a.add_line(0, 0, 0, -60)  # path along +Z (Top sketch y -> -Z)
    await a.exit_sketch()
    await a.create_sketch("Front")
    await a.add_arc(0, 0, -10, 0, 10, 0)
    await a.exit_sketch()
    m = _flag(a.currentModel, "ClearSelection2")
    m.ClearSelection2(True)
    sel(m, "Sketch2", 1)
    sel(m, "Sketch1", 4, True)
    fm = _flag(m.FeatureManager, "InsertSweepSurface3")
    try:
        f = fm.InsertSweepSurface3(False, 0, False, False, 0, 0, 0, True, True,
                                   0.0, True, False, 0.0, 0)
        print("sweep surface", f is not None, sheets(m))
    except Exception:
        traceback.print_exc()

    # 6. Lofted surface between two open lines.
    assert (await a.create_part()).is_success
    await a.create_sketch("Front")
    await a.add_line(-20, 0, 20, 0)
    await a.exit_sketch()
    await a.create_sketch("Right")
    await a.add_line(-30, 40, -30, 60)
    await a.exit_sketch()
    m = _flag(a.currentModel, "ClearSelection2")
    m.ClearSelection2(True)
    sel(m, "Sketch1", 1)
    sel(m, "Sketch2", 1, True)
    fm = _flag(m, "InsertLoftRefSurface2")
    try:
        f = fm.InsertLoftRefSurface2(False, True, False, 1.0, 0, 0)
        print("loft surface", f is not None, sheets(m))
    except Exception:
        traceback.print_exc()

    # 7. Knit: six planar faces of a cube made with extruded surfaces + planar caps.
    assert (await a.create_part()).is_success
    await a.create_sketch("Top")
    await a.add_rectangle(0, 0, 20, 20)
    await a.exit_sketch()
    m = _flag(a.currentModel, "ClearSelection2", "InsertPlanarRefSurface")
    m.ClearSelection2(True)
    sel(m, "Sketch1")
    fm = _flag(m.FeatureManager, "FeatureExtruRefSurface3", "InsertSewRefSurface")
    fm.FeatureExtruRefSurface3(True, False, 0, 0.0, 0, 0, 0.02, 0.0, False, False,
                               False, False, 0.0, 0.0, False, False, False, False,
                               True, True, False, False)
    print("box with caps?", sheets(m))
    m.ClearSelection2(True)
    for b in as_list(_flag(m, "GetBodies2").GetBodies2(1, False)):
        sd = _flag(m.SelectionManager, "CreateSelectData").CreateSelectData()
        _flag(b, "Select2").Select2(True, sd)
    try:
        f = fm.InsertSewRefSurface(False, True, False, 0.0001, 0.0001)
        print("knit", f is not None, "solids", solids(m), "sheets", sheets(m))
    except Exception:
        traceback.print_exc()


if __name__ == "__main__":
    asyncio.run(main())
