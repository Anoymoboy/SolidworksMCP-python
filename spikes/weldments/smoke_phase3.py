"""Smoke: get_structural_member and edit_structural_member on the frame.

    $env:PYTHONPATH = "src"
    .venv\\Scripts\\python.exe spikes\\weldments\\smoke_phase3.py
"""

from __future__ import annotations

import asyncio

from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter

TUBE = ("ansi inch", "square tube", "2 x 2 x 0.25")
FRAME = [([0, 0, 0], [500, 0, 0]), ([500, 0, 0], [500, 300, 0]),
         ([500, 300, 0], [0, 300, 0]), ([0, 300, 0], [0, 0, 0]), ([0, 0, 0], [0, 0, 400])]


async def main() -> None:
    adapter = PyWin32Adapter({})
    await adapter.connect()
    assert (await adapter.create_part()).is_success
    await adapter.create_3d_sketch()
    for a, b in FRAME:
        await adapter.add_3d_line(a, b)
    await adapter.exit_sketch()
    built = await adapter.add_structural_member(
        "3DSketch1", *TUBE,
        [{"segments": ["Line1", "Line2", "Line3", "Line4"]}, {"segments": ["Line5"]}])
    name = built.data["feature"]
    print("READ", await adapter.get_structural_member(name))
    r = await adapter.edit_structural_member(name, size="3 x 3 x 0.25")
    print("SIZE", r.error or (r.data["feature"], r.data["renamed_from"], r.data["size"], r.data["members"]))
    name = r.data["feature"] if r.is_success else name
    r = await adapter.edit_structural_member(
        name, groups=[{"group": 1, "gap_within_group_mm": 5}, {"group": 2, "rotation_deg": 45}])
    print("GROUPS", r.error or (r.data["groups"], [m["length_mm"] for m in r.data["members"]]))
    name = r.data["feature"] if r.is_success else name
    r = await adapter.edit_structural_member(
        name, standard="ansi inch", profile_type="rectangular tube", size="3 x 2 x 0.25")
    print("PROFILE", r.error or (r.data["feature"], r.data["profile_type"], r.data["size"]))
    name = r.data["feature"] if r.is_success else name
    print("BAD SIZE", (await adapter.edit_structural_member(name, size="9 x 9")).error)
    print("BAD GROUP", (await adapter.edit_structural_member(name, groups=[{"group": 3, "rotation_deg": 1}])).error)
    print("BAD NAME", (await adapter.get_structural_member("Weldment")).error)
    await adapter.close_model(False)


if __name__ == "__main__":
    asyncio.run(main())
