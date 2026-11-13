"""Probe: which selection marks Unfold and Fold read (phase 3).

Each case rebuilds the L channel of ``probe_unfold_fold.py``. Unfold with the
marks swapped; Fold with only the flat bend faces; Fold with the short leg as
the fixed face. Closes only the documents it opened.

    $env:PYTHONPATH = "src;spikes\\sheet_metal"
    .venv\\Scripts\\python.exe spikes\\sheet_metal\\probe_fold_marks.py
"""

from __future__ import annotations

import asyncio

from fastmcp import FastMCP
from probe_unfold_fold import box, faces, l_channel

from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter
from solidworks_mcp.adapters.solidworks import sheet_metal as sm
from solidworks_mcp.adapters.solidworks.features import _BodyEntityPicker
from solidworks_mcp.tools.sheet_metal import register_sheet_metal_tools


def select(a, model, picks):
    picker = _BodyEntityPicker(a)
    model.ClearSelection2(True)
    for n, (face, mark) in enumerate(picks):
        picker.select(face, n > 0, mark)


async def main() -> None:
    a = PyWin32Adapter({})
    await a.connect()
    before = {d["title"] for d in (await a.list_open_documents()).data}
    mcp = FastMCP("p")
    await register_sheet_metal_tools(mcp, a, {})
    tools = {t.name: t.fn for t in await mcp.list_tools()}

    def long_leg(fs):
        return [f for k, b, f in fs if k == "plane" and abs(b[1] - b[4]) < 0.01 and b[3] <= 96.1 and b[3] - b[0] > 50]

    try:
        from solidworks_mcp.adapters.solidworks.features import _null_callout

        await l_channel(a, tools)
        model = sm._flag(a.currentModel, "ClearSelection2", "InsertSheetMetalUnfold", "InsertSheetMetalFold", "ForceRebuild3")
        bend_features = [f for f in a._sm_features() if a._sm_type(f) in sm._BEND_TYPES]
        print("bend features", [(str(f.Name), a._sm_type(f)) for f in bend_features])
        fs = faces(a)
        model.ClearSelection2(True)
        picker = _BodyEntityPicker(a)
        picker.select(long_leg(fs)[0], False, 1)
        for f in bend_features:
            print("  select feature", sm._flag(f, "Select2").Select2(True, 0))
        model.InsertSheetMetalUnfold()
        model.ForceRebuild3(True)
        print("UNFOLD by bend features", box(a))
        unfold = a._sm_latest("UnFold")
        data = sm._flag(sm._flag(unfold, "GetDefinition").GetDefinition(), "AccessSelections", "ReleaseSelectionAccess")
        data.AccessSelections(model, _null_callout())
        bends = list(data.Bends or ())
        print("  unfold bends", [str(b.Name) for b in bends])
        data.ReleaseSelectionAccess()
        fs = faces(a)
        model.ClearSelection2(True)
        picker = _BodyEntityPicker(a)
        picker.select(long_leg(fs)[0], False, 1)
        bend_features = [f for f in a._sm_features() if a._sm_type(f) in sm._BEND_TYPES]
        for f in bend_features:
            sm._flag(f, "Select2").Select2(True, 0)
        model.InsertSheetMetalFold()
        model.ForceRebuild3(True)
        print("FOLD by bend features", box(a), [a._sm_type(f) for f in a._sm_top_features()][-4:])
    finally:
        for doc in (await a.list_open_documents()).data:
            if doc["title"] not in before:
                a.swApp.CloseDoc(doc["title"])


if __name__ == "__main__":
    asyncio.run(main())
