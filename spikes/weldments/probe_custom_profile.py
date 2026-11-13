"""Probe: save a sketch as a weldment profile in the library, then use it.

1. New part, Front plane sketch: a 40 x 20 mm rectangle around the origin with
   a 34 x 14 mm rectangle inside (a 3 mm wall tube). Exit the sketch.
2. Optionally set a DESCRIPTION custom property.
3. Select the sketch (SelectByID2 "SKETCH"), SaveAs3 to
   <library>\\mcp-probe\\flat tube\\40 x 20 x 3.sldlfp (one file per size),
   with and without the sketch selected.
4. New part, a 300 mm 3D line, add_structural_member("mcp-probe",
   "flat tube", "40 x 20 x 3"): body box, cut list DESCRIPTION and LENGTH.
5. Clean up the probe's library folder.

    $env:PYTHONPATH = "src"
    .venv\\Scripts\\python.exe spikes\\weldments\\probe_custom_profile.py
"""

from __future__ import annotations

import asyncio
import os
import shutil

from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter
from solidworks_mcp.adapters.solidworks import sheet_metal as sm
from solidworks_mcp.adapters.solidworks.features import _null_callout


async def profile_part(adapter, describe: bool) -> str:
    assert (await adapter.create_part()).is_success
    sketch = await adapter.create_sketch("Front")
    assert (await adapter.add_rectangle(-20, -10, 20, 10)).is_success
    assert (await adapter.add_rectangle(-17, -7, 17, 7)).is_success
    assert (await adapter.exit_sketch()).is_success
    if describe:
        r = await adapter.set_custom_property("DESCRIPTION", "FLAT TUBE 40 X 20 X 3")
        print("DESCRIPTION", r.is_success, r.error)
    return sketch.data


def save(adapter, sketch_name, path, select):
    model = sm._flag(adapter.currentModel, "ClearSelection2", "SaveAs3", "GetPathName")
    model.ClearSelection2(True)
    selected = None
    if select:
        selected = model.Extension.SelectByID2(sketch_name, "SKETCH", 0, 0, 0, False, 0,
                                               _null_callout(), 0)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    result = model.SaveAs3(path, 0, 2)
    return {"selected": selected, "save_result": result, "exists": os.path.exists(path),
            "doc_path": model.GetPathName()}


def box(adapter):
    bodies = sm._flag(adapter.currentModel, "GetBodies2").GetBodies2(0, True) or ()
    out = []
    for b in bodies:
        x = sm._flag(b, "GetBodyBox").GetBodyBox()
        out.append(tuple(round((x[i + 3] - x[i]) * 1000, 2) for i in range(3)))
    return out


async def main() -> None:
    adapter = PyWin32Adapter({})
    await adapter.connect()
    root = adapter._wm_library_root()
    folder = os.path.join(root, "mcp-probe")
    for select, describe in ((True, True), (False, False)):
        shutil.rmtree(folder, ignore_errors=True)
        path = os.path.join(folder, "flat tube", "40 x 20 x 3.sldlfp")
        name = await profile_part(adapter, describe)
        r = adapter._handle_com_operation("save", lambda: save(adapter, name, path, select))
        print("SAVE select", select, r.data if r.is_success else r.error)
        await adapter.close_model(False)
        listed = await adapter.list_weldment_profiles("mcp-probe")
        print("LISTED", listed.data["standards"] if listed.is_success else listed.error)

        assert (await adapter.create_part()).is_success
        await adapter.create_3d_sketch()
        await adapter.add_3d_line([0, 0, 0], [300, 0, 0])
        await adapter.exit_sketch()
        m = await adapter.add_structural_member(
            "3DSketch1", "mcp-probe", "flat tube", "40 x 20 x 3", [{"segments": ["Line1"]}])
        print("MEMBER", m.error or (m.data["body_count"], m.data["volume_mm3"], m.data["members"]))
        print("BOX", adapter._handle_com_operation("b", lambda: box(adapter)).data)
        await adapter.close_model(False)
    shutil.rmtree(folder, ignore_errors=True)
    print("CLEANED", not os.path.exists(folder))


if __name__ == "__main__":
    asyncio.run(main())
