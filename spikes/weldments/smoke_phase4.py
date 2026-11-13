"""Smoke: create_weldment_profile, then a member with it; cleans its folder.

    $env:PYTHONPATH = "src"
    .venv\\Scripts\\python.exe spikes\\weldments\\smoke_phase4.py
"""

from __future__ import annotations

import asyncio
import os
import shutil

from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter


async def profile_sketch(adapter) -> str:
    assert (await adapter.create_part()).is_success
    sketch = await adapter.create_sketch("Front")
    await adapter.add_rectangle(-20, -10, 20, 10)
    await adapter.add_rectangle(-17, -7, 17, 7)
    await adapter.exit_sketch()
    return sketch.data


async def main() -> None:
    adapter = PyWin32Adapter({})
    await adapter.connect()
    folder = os.path.join(adapter._wm_library_root(), "mcp-smoke")
    shutil.rmtree(folder, ignore_errors=True)
    try:
        name = await profile_sketch(adapter)
        r = await adapter.create_weldment_profile(name, "mcp-smoke", "flat tube", "40 x 20 x 3")
        print("SAVE", r.error or r.data)
        name = await profile_sketch(adapter)
        again = await adapter.create_weldment_profile(name, "mcp-smoke", "flat tube", "40 x 20 x 3")
        print("DUPLICATE", again.error)
        over = await adapter.create_weldment_profile(
            name, "mcp-smoke", "flat tube", "40 x 20 x 3", "MY TUBE", overwrite=True)
        print("OVERWRITE", over.error or over.data["description"])
        assert (await adapter.create_part()).is_success
        await adapter.create_3d_sketch()
        await adapter.add_3d_line([0, 0, 0], [300, 0, 0])
        await adapter.exit_sketch()
        m = await adapter.add_structural_member(
            "3DSketch1", "mcp-smoke", "flat tube", "40 x 20 x 3", [{"segments": ["Line1"]}])
        print("MEMBER", m.error or (m.data["volume_mm3"], m.data["members"]))
        await adapter.close_model(False)
    finally:
        shutil.rmtree(folder, ignore_errors=True)
        print("CLEANED", not os.path.exists(folder))


if __name__ == "__main__":
    asyncio.run(main())
