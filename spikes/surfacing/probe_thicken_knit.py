"""Probe: thicken a surface body, knit an open set and a closed set.

    $env:PYTHONPATH = "src"
    .venv/Scripts/python.exe spikes/surfacing/probe_thicken_knit.py
"""

from __future__ import annotations

import asyncio
import traceback

from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter
from solidworks_mcp.adapters.solidworks.com_utils import as_list
from solidworks_mcp.adapters.solidworks.weldments import _flag

from probe_basic import sel, sheets, solids  # noqa: E402


def select_body(m, body, append, mark=0):
    sd = _flag(m.SelectionManager, "CreateSelectData").CreateSelectData()
    sd.Mark = mark
    return _flag(body, "Select2").Select2(append, sd)


def sheet_bodies(m):
    return as_list(_flag(m, "GetBodies2").GetBodies2(1, False))


async def main() -> None:
    a = PyWin32Adapter({})
    await a.connect()

    for direction in (0, 1, 2):
        assert (await a.create_part()).is_success
        await a.create_sketch("Front")
        await a.add_arc(0, 0, -40, 0, 40, 0)
        await a.exit_sketch()
        m = _flag(a.currentModel, "ClearSelection2")
        sel(m, "Sketch1")
        fm = _flag(m.FeatureManager, "FeatureExtruRefSurface3", "FeatureBossThicken")
        fm.FeatureExtruRefSurface3(True, False, 0, 0.0, 0, 0, 0.05, 0.0, False, False,
                                   False, False, 0.0, 0.0, False, False, False, False,
                                   False, False, False, False)
        m.ClearSelection2(True)
        print("select body", select_body(m, sheet_bodies(m)[0], False))
        try:
            f = fm.FeatureBossThicken(0.002, direction, 0, False, True, True, True)
            print("thicken dir", direction, f is not None, solids(m))
        except Exception:
            traceback.print_exc()

    # thicken with fill volume on a closed set
    # Knit: extruded square (4 sides) + two planar caps.
    for solid in (True, False):
        assert (await a.create_part()).is_success
        await a.create_sketch("Top")
        await a.add_rectangle(0, 0, 20, 20)
        await a.exit_sketch()
        await a.create_sketch("Top")
        await a.add_rectangle(0, 0, 20, 20)
        await a.exit_sketch()
        m = _flag(a.currentModel, "ClearSelection2", "InsertPlanarRefSurface",
                  "CreatePlaneAtOffset3")
        sel(m, "Sketch1")
        fm = _flag(m.FeatureManager, "FeatureExtruRefSurface3", "InsertSewRefSurface",
                   "InsertRefPlane")
        fm.FeatureExtruRefSurface3(True, False, 0, 0.0, 0, 0, 0.02, 0.0, False, False,
                                   False, False, 0.0, 0.0, False, False, False, False,
                                   False, False, False, False)
        m.ClearSelection2(True)
        sel(m, "Sketch2")
        m.InsertPlanarRefSurface()
        print("before knit", sheets(m))
        # top cap: planar surface from the top edges -> use fill? skip; knit open
        m.ClearSelection2(True)
        for b in sheet_bodies(m):
            select_body(m, b, True)
        try:
            f = fm.InsertSewRefSurface(False, solid, False, 0.0001, 0.0001)
            print("knit solid=", solid, f is not None, "solids", solids(m), "sheets", sheets(m))
        except Exception:
            traceback.print_exc()


if __name__ == "__main__":
    asyncio.run(main())
