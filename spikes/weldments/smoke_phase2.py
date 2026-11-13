"""Smoke: the phase 2 adapter methods on the probe's L (no tool layer).

    $env:PYTHONPATH = "src"
    .venv\\Scripts\\python.exe spikes\\weldments\\smoke_phase2.py
"""

from __future__ import annotations

import asyncio

from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter

TUBE = ("ansi inch", "square tube", "2 x 2 x 0.25")


async def l_frame(adapter, corner: str) -> None:
    assert (await adapter.create_part()).is_success
    assert (await adapter.create_3d_sketch()).is_success
    await adapter.add_3d_line([0, 0, 0], [400, 0, 0])
    await adapter.add_3d_line([0, 0, 0], [0, 300, 0])
    await adapter.exit_sketch()
    r = await adapter.add_structural_member(
        "3DSketch1", *TUBE, [{"segments": ["Line1", "Line2"], "corner_treatment": corner}]
    )
    assert r.is_success, r.error


async def main() -> None:
    adapter = PyWin32Adapter({})
    await adapter.connect()

    await l_frame(adapter, "none")
    r = await adapter.trim_extend_members("end_butt1", [[200, 25.4, 0]], [[25.4, 150, 0]])
    print("BUTT1", r.error or {k: r.data[k] for k in ("feature", "body_count", "members")})
    await adapter.close_model(False)

    await l_frame(adapter, "none")
    r = await adapter.trim_extend_members(
        "end_butt1", [[200, 25.4, 0]], [[25.4, 150, 0]], gap_mm=2
    )
    print("BUTT1 gap 2", r.error or r.data["members"])
    await adapter.close_model(False)

    await l_frame(adapter, "miter")
    r = await adapter.add_end_cap([400, 0, 20], 5, offset_mm=3)
    print("CAP", r.error or r.data)
    r = await adapter.add_gusset([[100, 25.4, 0], [25.4, 100, 0]], 50, 50, 5)
    print("GUSSET", r.error or r.data)
    r = await adapter.add_gusset([[100, 25.4, 0], [999, 0, 0]], 50, 50, 5)
    print("GUSSET bad point", r.error)
    await adapter.close_model(False)

    assert (await adapter.create_part()).is_success
    r = await adapter.add_end_cap([0, 0, 0], 5)
    print("CAP not weldment", r.error)
    await adapter.close_model(False)


if __name__ == "__main__":
    asyncio.run(main())
