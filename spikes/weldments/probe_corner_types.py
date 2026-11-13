"""Probe: which CornerTreatmentType value is miter / butt 1 / butt 2.

Per body extents (mm) of the 500 x 300 rectangle frame, rectangle only (one
group), for: no corner treatment, and types 1, 2, 3 with ApplyCornerTreatment.
Also reads ANGLE1 from the cut list.

    $env:PYTHONPATH = "src;spikes\\weldments"
    .venv\\Scripts\\python.exe spikes\\weldments\\probe_corner_types.py
"""

from __future__ import annotations

import asyncio
import time

from probe_frame_options import frame_sketch
from spike_weldment import CONFIG, PROFILE, dispatch_array, op

from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter
from solidworks_mcp.adapters.solidworks import sheet_metal as sm
import pythoncom, win32com.client as _w
NULL = _w.VARIANT(pythoncom.VT_DISPATCH, None)


def build(adapter, segs, corner):
    fm = sm._flag(adapter.currentModel.FeatureManager, "InsertWeldmentFeature",
                  "CreateStructuralMemberGroup", "InsertStructuralWeldment5")
    fm.InsertWeldmentFeature()
    g = fm.CreateStructuralMemberGroup()
    g.Segments = dispatch_array(segs)
    if corner is not None:
        g.ApplyCornerTreatment = True
        g.CornerTreatmentType = corner
    feat = fm.InsertStructuralWeldment5(PROFILE, 1, True, dispatch_array([g]), CONFIG)
    data = sm._flag(feat, "GetDefinition").GetDefinition()
    return {
        "feat": feat.Name,
        "apply": data.ApplyCornerTreatment,
        "type": data.CornerTreatmentType,
    }


def extents(adapter):
    bodies = sm._flag(adapter.currentModel, "GetBodies2").GetBodies2(0, True) or ()
    out = []
    for b in bodies:
        box = sm._flag(b, "GetBodyBox").GetBodyBox()
        out.append(tuple(round((box[i + 3] - box[i]) * 1000, 2) for i in range(3)))
    return sorted(out)


async def main() -> None:
    adapter = PyWin32Adapter({})
    await adapter.connect()
    for corner in (None, 1, 2, 3):
        assert (await adapter.create_part()).is_success
        s = op(adapter, "sk", lambda: frame_sketch(adapter, False))
        info = op(adapter, "w", lambda: build(adapter, s["rect"], corner))
        time.sleep(0.4)
        cut = await adapter.get_cut_list_properties()
        angles = [
            (c["properties"].get("LENGTH", {}).get("resolved"),
             c["properties"].get("ANGLE1", {}).get("resolved"))
            for c in (cut.data or {}).get("cut_lists", [])
        ] if cut.is_success else cut.error
        print("CORNER", corner, info, op(adapter, "e", lambda: extents(adapter)), angles)
        await adapter.close_model(False)


if __name__ == "__main__" and not __import__("sys").argv[1:]:
    asyncio.run(main())


def edit_corner(adapter, feat_name, corner, level):
    model = sm._flag(adapter.currentModel, "FeatureByName")
    feat = sm._flag(model.FeatureByName(feat_name), "GetDefinition", "ModifyDefinition")
    data = sm._flag(feat.GetDefinition(), "AccessSelections", "ReleaseSelectionAccess")
    data.AccessSelections(model, NULL)
    try:
        if level == "feature":
            data.ApplyCornerTreatment = True
            data.CornerTreatmentType = corner
        else:
            groups = list(data.Groups)
            for g in groups:
                g.ApplyCornerTreatment = True
                g.CornerTreatmentType = corner
            data.Groups = dispatch_array(groups)
        ok = feat.ModifyDefinition(data, model, NULL)
    except Exception:
        data.ReleaseSelectionAccess()
        raise
    return ok


async def edit_main() -> None:
    adapter = PyWin32Adapter({})
    await adapter.connect()
    for level in ("feature", "group"):
        for corner in (2, 3):
            assert (await adapter.create_part()).is_success
            s = op(adapter, "sk", lambda: frame_sketch(adapter, False))
            info = op(adapter, "w", lambda: build(adapter, s["rect"], None))
            ok = op(adapter, "edit", lambda: edit_corner(adapter, info["feat"], corner, level))
            time.sleep(0.4)
            print("EDIT", level, corner, ok, op(adapter, "e", lambda: extents(adapter)))
            await adapter.close_model(False)


if __name__ == "__main__" and __import__("sys").argv[1:] == ["edit"]:
    asyncio.run(edit_main())


async def sweep_main() -> None:
    adapter = PyWin32Adapter({})
    await adapter.connect()
    for corner in range(0, 7):
        assert (await adapter.create_part()).is_success
        s = op(adapter, "sk", lambda: frame_sketch(adapter, False))
        info = op(adapter, "w", lambda: build(adapter, s["rect"], corner))
        def _read():
            m = sm._flag(adapter.currentModel, "ForceRebuild3", "FeatureByName")
            m.ForceRebuild3(True)
            d = sm._flag(m.FeatureByName(info["feat"]), "GetDefinition").GetDefinition()
            g = list(d.Groups)[0]
            return {"g_apply": g.ApplyCornerTreatment, "g_type": g.CornerTreatmentType,
                    "merge": g.MiterMergeCondition}
        print("SWEEP", corner, info if "error" in info else "",
              op(adapter, "r", _read), op(adapter, "e", lambda: extents(adapter)))
        await adapter.close_model(False)


if __name__ == "__main__" and __import__("sys").argv[1:] == ["sweep"]:
    asyncio.run(sweep_main())
