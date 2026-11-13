"""Smoke: manage_cut_list and insert_weldment_cut_list on a mitred frame + leg.

Closes only the documents it opened.

    $env:PYTHONPATH = "src"
    .venv\\Scripts\\python.exe spikes\\weldments\\smoke_phase5.py
"""

from __future__ import annotations

import asyncio
import os
import tempfile

from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter

RECT = [([0, 0, 0], [500, 0, 0]), ([500, 0, 0], [500, 300, 0]),
        ([500, 300, 0], [0, 300, 0]), ([0, 300, 0], [0, 0, 0])]


def show(r):
    return r.error if not r.is_success else r.data


async def main() -> None:
    adapter = PyWin32Adapter({})
    await adapter.connect()
    before = {d["title"] for d in (await adapter.list_open_documents()).data}
    folder = tempfile.mkdtemp(prefix="mcp_cutlist_")
    path = os.path.join(folder, os.path.basename(folder) + ".sldprt")
    try:
        assert (await adapter.create_part()).is_success
        await adapter.create_3d_sketch()
        for s, e in [*RECT, ([0, 0, 0], [0, 0, 400])]:
            await adapter.add_3d_line(s, e)
        await adapter.exit_sketch()
        await adapter.add_structural_member(
            "3DSketch1", "ansi inch", "square tube", "2 x 2 x 0.25",
            [{"segments": ["Line1", "Line2", "Line3", "Line4"]}, {"segments": ["Line5"]}])
        r = await adapter.manage_cut_list()
        print("READ", show(r))
        names = [f["name"] for f in r.data["folders"]]
        print("RENAME", show(await adapter.manage_cut_list(
            names[0], rename_to="Long rails", properties={"FINISH": "PAINT BLACK"})))
        print("DUP", show(await adapter.manage_cut_list("long rails", rename_to=names[1])))
        print("MISSING", show(await adapter.manage_cut_list("nope", exclude=True)))
        r = await adapter.manage_cut_list(names[2], exclude=True, automatic_update=True)
        print("EXCLUDE", show(r))
        print("SAVE", (await adapter.save_file(path)).error)
        print("DRAWING", (await adapter.create_drawing()).error)
        v = await adapter.create_drawing_view({"model_path": path, "orientation": "isometric"})
        print("VIEW", show(v))
        print("TABLE", show(await adapter.insert_weldment_cut_list(v.data["name"])))
        print("TABLE XY", show(await adapter.insert_weldment_cut_list(
            v.data["name"], x_mm=20, y_mm=250)))
        print("NO VIEW", show(await adapter.insert_weldment_cut_list("Drawing View9")))
    finally:
        for doc in (await adapter.list_open_documents()).data:
            if doc["title"] not in before:
                adapter.swApp.CloseDoc(doc["title"])


if __name__ == "__main__":
    asyncio.run(main())
