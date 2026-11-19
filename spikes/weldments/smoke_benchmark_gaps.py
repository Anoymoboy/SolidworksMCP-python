"""Smoke (weldment-full-benchmark-gaps): the new miter gap and plane-trim extend,
through the adapter, on the benchmark's B part.

Q9: the Q8 frame (top rails mitred with a 3 mm gap, legs, bottom rails),
then miter_corner(Line3, Line4, Line7, gap_mm=3) on the pre-mitred rails.
The leg must be 240,457.50 mm3.

Q11: the short WLDM1C diagonal on Line13, rotated 90, trimmed 4 mm off the
two rails with extend. It must be 440,012.8 mm3.

    $env:PYTHONPATH = "src"
    .venv\\Scripts\\python.exe spikes\\weldments\\smoke_benchmark_gaps.py
"""

from __future__ import annotations

import asyncio

from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter

B = r"C:\Users\user\Documents\SolidWorks\weldment benchmark\B.SLDPRT"
FRAME = [
    {"segments": ["Line1", "Line2", "Line3", "Line4"], "corner_treatment": "miter",
     "gap_within_group_mm": 3},
    {"segments": ["Line5", "Line6", "Line7", "Line8"], "corner_treatment": "none"},
    {"segments": ["Line26", "Line27", "Line28", "Line29"], "corner_treatment": "none"},
]


async def volume_at(adapter, point) -> float:
    r = await adapter.get_body_mass_properties([point])
    assert r.is_success, r.error
    return r.data["total"]["volume_mm3"]


async def q9(adapter) -> None:
    await adapter.open_model(B)
    r = await adapter.add_structural_member("3DSketch1", "Benchmark", "WLDM2C", "WLDM2C", FRAME)
    assert r.is_success, r.error
    r = await adapter.miter_corner("3DSketch1", ["Line3", "Line4", "Line7"], 3.0)
    print("Q9 miter:", r.status, r.error, (r.data or {}).get("squared_off"))
    print("Q9 leg volume:", await volume_at(adapter, [18.5, 300, -1400]),
          "expected 240457.50")
    await adapter.close_model(False)


async def q11(adapter) -> None:
    await adapter.open_model(B)
    r = await adapter.add_structural_member(
        "3DSketch1", "Benchmark", "WLDM1C", "WLDM1C",
        [{"segments": ["Line13"], "corner_treatment": "none", "rotation_deg": 90}])
    assert r.is_success, r.error
    for point, normal in (([-977.5 - 4, 600, 0], [1, 0, 0]),
                          ([-500, 600, -22.5 + 4], [0, 0, -1])):
        r = await adapter.trim_members_to_plane(
            [[-746, 623, -254]], point_mm=point, normal=normal, extend=True,
            gap_mm=4.0)
        print("Q11 trim:", r.status, r.error, (r.data or {}).get("extended"))
    print("Q11 diagonal volume:", await volume_at(adapter, [-746, 623, -254]),
          "expected 440012.8")
    await adapter.close_model(False)


async def main() -> None:
    adapter = PyWin32Adapter({})
    await adapter.connect()
    await q9(adapter)
    await q11(adapter)


asyncio.run(main())
