"""Smoke (weldment-full-benchmark-gaps): pierce_point and the edit fallback on D3.

Benchmark Q17: legs A (Line20) and B (Line19) in WLDM1C, pierced at the
midpoint of a short side, the 72 mm side aligned with lower segments 1
(Line15) and 2 (Line8). Built at rotation 0, then edited to 180 (the edit
that failed with "Groups can not be set"). The legs' centres of mass must
be (445.17, -1061.19) and (584.20, -1684.46) in x and z.

    $env:PYTHONPATH = "src"
    .venv\\Scripts\\python.exe spikes\\weldments\\smoke_benchmark_pierce.py
"""

from __future__ import annotations

import asyncio

from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter

D3 = r"C:\Users\user\Documents\SolidWorks\weldment benchmark\D3.SLDPRT"


async def legs(adapter) -> list:
    r = await adapter.get_body_mass_properties()
    return sorted(
        [round(b["center_of_mass_mm"][0], 2), round(b["center_of_mass_mm"][2], 2)]
        for b in r.data["bodies"]
        if "Structural Member1" not in b["name"]
    )


async def main() -> None:
    adapter = PyWin32Adapter({})
    await adapter.connect()
    await adapter.open_model(D3)
    r = await adapter.add_structural_member(
        "3DSketch1", "Benchmark", "WLDM1C", "WLDM1C",
        [{"segments": ["Line20"], "corner_treatment": "none",
          "align_with_segment": "Line15", "align_axis": "vertical"},
         {"segments": ["Line19"], "corner_treatment": "none",
          "align_with_segment": "Line8", "align_axis": "vertical"}],
        "bottom_mid")
    print("add:", r.status, r.error, (r.data or {}).get("pierce_point_mm"))
    print("legs at rotation 0:", await legs(adapter))
    e = await adapter.edit_structural_member(
        r.data["feature"],
        groups=[{"group": 1, "rotation_deg": 180.0}, {"group": 2, "rotation_deg": 180.0}])
    print("edit:", e.status, e.error, (e.data or {}).get("pierce_point_mm"),
          [g["rotation_deg"] for g in (e.data or {}).get("groups", [])])
    print("legs at rotation 180:", await legs(adapter),
          "expected [[445.17, -1061.19], [584.2, -1684.46]]")
    await adapter.close_model(False)


asyncio.run(main())
