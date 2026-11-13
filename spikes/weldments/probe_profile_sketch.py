"""Probe: the profile sketch a size/profile edit leaves at the top of the tree.

On a fresh part: the frame member, edited to 3 x 3 x 0.25. Lists the top
level features and the member's sub-features before and after, then tries
hiding the stray sketch (BlankSketch) and, on a second part, deleting it,
checking the member still rebuilds with the same body count.

    $env:PYTHONPATH = "src"
    .venv\\Scripts\\python.exe spikes\\weldments\\probe_profile_sketch.py
"""

from __future__ import annotations

import asyncio

from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter
from solidworks_mcp.adapters.solidworks import sheet_metal as sm

TUBE = ("ansi inch", "square tube", "2 x 2 x 0.25")
FRAME = [([0, 0, 0], [500, 0, 0]), ([500, 0, 0], [500, 300, 0]),
         ([500, 300, 0], [0, 300, 0]), ([0, 300, 0], [0, 0, 0])]


def top_and_subs(adapter, member_name):
    model = sm._flag(adapter.currentModel, "FirstFeature", "FeatureByName")
    top = []
    f = model.FirstFeature()
    while f is not None:
        sm._flag(f, "GetTypeName2", "GetNextFeature")
        if f.GetTypeName2() in ("ProfileFeature", "3DProfileFeature", "WeldMemberFeat"):
            top.append((f.Name, f.GetTypeName2()))
        f = f.GetNextFeature()
    member = sm._flag(model.FeatureByName(member_name), "GetFirstSubFeature")
    subs = []
    s = member.GetFirstSubFeature() if member else None
    while s is not None:
        sm._flag(s, "GetTypeName2", "GetNextSubFeature")
        subs.append((s.Name, s.GetTypeName2()))
        s = s.GetNextSubFeature()
    return {"top": top, "member_subs": subs}


def bodies(adapter):
    return len(sm._flag(adapter.currentModel, "GetBodies2").GetBodies2(0, True) or ())


async def frame(adapter):
    assert (await adapter.create_part()).is_success
    await adapter.create_3d_sketch()
    for a, b in FRAME:
        await adapter.add_3d_line(a, b)
    await adapter.exit_sketch()
    r = await adapter.add_structural_member("3DSketch1", *TUBE, [{"segments": ["Line1", "Line2", "Line3", "Line4"]}])
    return r.data["feature"]


async def main() -> None:
    adapter = PyWin32Adapter({})
    await adapter.connect()
    for action in ("blank", "delete"):
        name = await frame(adapter)
        op = adapter._handle_com_operation
        print("BEFORE", op("t", lambda: top_and_subs(adapter, name)).data)
        r = await adapter.edit_structural_member(name, size="3 x 3 x 0.25")
        name = r.data["feature"]
        info = op("t", lambda: top_and_subs(adapter, name)).data
        print("AFTER", info)
        stray = [n for n, t in info["top"] if t == "ProfileFeature"]

        def _act():
            model = sm._flag(adapter.currentModel, "ClearSelection2", "BlankSketch",
                             "EditDelete", "ForceRebuild3", "FeatureByName")
            out = {}
            for n in stray:
                feat = sm._flag(model.FeatureByName(n), "Select2")
                model.ClearSelection2(True)
                out["selected"] = feat.Select2(False, 0)
                if action == "blank":
                    model.BlankSketch()
                    out["visible"] = adapter._attempt(lambda: feat.Visible)
                else:
                    out["deleted"] = model.EditDelete()
                model.ClearSelection2(True)
            out["rebuild"] = model.ForceRebuild3(True)
            out["bodies"] = bodies(adapter)
            return out

        print(action.upper(), stray, op("a", _act).data)
        print("FINAL", op("t", lambda: top_and_subs(adapter, name)).data)
        await adapter.close_model(False)


if __name__ == "__main__":
    asyncio.run(main())
