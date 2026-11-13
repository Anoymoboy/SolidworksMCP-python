"""Probe: what the phase-1 tools need beyond the core path.

- Does ``ISketchManager.InsertSketch(True)`` (what ``exit_sketch`` calls) close
  a 3D sketch too? Segment names (``ISketchSegment.GetName``).
- Profile sizes without opening the file: ``ISldWorks.GetConfigurationNames``.
- The weldment profile folder: ``ISldWorks.GetSearchFolders`` /
  ``GetUserPreferenceStringValue`` scanned for "weldment".
- ``IStructuralMemberGroup.CornerTreatmentType`` values 1..3 and the gaps:
  the 500 x 300 frame's member lengths read from the cut list.
- A group with a branch (rectangle + leg in one group): error or not.

    $env:PYTHONPATH = "src;spikes\\weldments"
    .venv\\Scripts\\python.exe spikes\\weldments\\probe_frame_options.py
"""

from __future__ import annotations

import asyncio
import time

from spike_weldment import CONFIG, PROFILE, dispatch_array, op, summary

from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter
from solidworks_mcp.adapters.solidworks import sheet_metal as sm


def frame_sketch(adapter, close_with_insert_sketch: bool) -> dict:
    model = sm._flag(adapter.currentModel, "Insert3DSketch2", "ClearSelection2",
                     "GetActiveSketch2")
    sk = sm._flag(adapter.currentModel.SketchManager, "CreateLine", "InsertSketch")
    model.ClearSelection2(True)
    model.Insert3DSketch2(True)
    sk.AddToDB = True
    pts = [(0, 0, 0), (0.5, 0, 0), (0.5, 0.3, 0), (0, 0.3, 0)]
    rect = [sk.CreateLine(*pts[i], *pts[(i + 1) % 4]) for i in range(4)]
    leg = sk.CreateLine(0, 0, 0, 0, 0, 0.4)
    sk.AddToDB = False
    name = sk.ActiveSketch.Name
    if close_with_insert_sketch:
        sk.InsertSketch(True)
    else:
        model.Insert3DSketch2(True)
    still_open = adapter._attempt(lambda: model.GetActiveSketch2()) is not None
    names = [sm._flag(s, "GetName").GetName() for s in rect + [leg]]
    return {"sketch": name, "still_open": still_open, "names": names,
            "rect": rect, "leg": leg}


def build(adapter, groups_spec, corner: int | None, gap_within, gap_other):
    fm = sm._flag(adapter.currentModel.FeatureManager, "InsertWeldmentFeature",
                  "CreateStructuralMemberGroup", "InsertStructuralWeldment5")
    if not sm._flag(adapter.currentModel, "IsWeldment").IsWeldment():
        fm.InsertWeldmentFeature()
    groups = []
    for segs in groups_spec:
        g = fm.CreateStructuralMemberGroup()
        g.Segments = dispatch_array(segs)
        if corner is not None:
            g.ApplyCornerTreatment = True
            g.CornerTreatmentType = corner
        if gap_within is not None:
            g.GapWithinGroup = gap_within
        if gap_other is not None:
            g.GapForOtherGroups = gap_other
        groups.append(g)
    feat = fm.InsertStructuralWeldment5(PROFILE, 1, True, dispatch_array(groups), CONFIG)
    return None if feat is None else feat.Name


async def lengths(adapter) -> list:
    cut = await adapter.get_cut_list_properties()
    if not cut.is_success:
        return [cut.error]
    return [
        (c["body_count"], c["properties"].get("LENGTH", {}).get("resolved"))
        for c in cut.data["cut_lists"]
    ]


async def main() -> None:
    adapter = PyWin32Adapter({})
    await adapter.connect()
    app = sm._flag(adapter.swApp, "GetConfigurationNames", "GetSearchFolders",
                   "GetUserPreferenceStringValue")
    print("CONFIGS:", list(app.GetConfigurationNames(PROFILE) or ())[:8])
    hits = {}
    for i in range(0, 60):
        for label, fn in (("search", app.GetSearchFolders),
                          ("pref", app.GetUserPreferenceStringValue)):
            v = adapter._attempt(lambda f=fn, i=i: f(i))
            if v and "weldment" in str(v).lower():
                hits[f"{label}{i}"] = v
    print("FOLDER HITS:", hits)

    # Exit with InsertSketch(True), as exit_sketch does.
    assert (await adapter.create_part()).is_success
    s = op(adapter, "sk", lambda: frame_sketch(adapter, True))
    print("EXIT VIA InsertSketch:", s["sketch"], "still_open", s["still_open"], s["names"])
    await adapter.close_model(False) if hasattr(adapter, "close_model") else None

    cases = [
        ("corner 1", [0, 1], 1, None, None),
        ("corner 2", [0, 1], 2, None, None),
        ("corner 3", [0, 1], 3, None, None),
        ("miter gaps 5/10", [0, 1], 1, 0.005, 0.010),
        ("branch in one group", [2], None, None, None),
    ]
    for label, layout, corner, gw, go in cases:
        assert (await adapter.create_part()).is_success
        s = op(adapter, "sk", lambda: frame_sketch(adapter, False))
        if layout == [2]:
            spec = [s["rect"] + [s["leg"]]]
        else:
            spec = [s["rect"], [s["leg"]]]
        name = op(adapter, "w", lambda: build(adapter, spec, corner, gw, go))
        time.sleep(0.4)
        summ = op(adapter, "s", lambda: summary(adapter))
        print(label.upper(), "->", name, {k: summ.get(k) for k in ("bodies", "volume_mm3")},
              await lengths(adapter))
        await adapter.close_model(False)


if __name__ == "__main__":
    asyncio.run(main())
