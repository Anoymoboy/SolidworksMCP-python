"""Probe (weldment-full-benchmark-gaps D5): can LocateProfilePoint move a member?

On D3, add WLDM1C legs (centre pierce), list the member feature's profile
sketch and its points, then set IStructuralMemberFeatureData.LocateProfilePoint
to a corner point of that sketch and commit. A leg that moves 23/36 mm off
its line means the API works.

    $env:PYTHONPATH = "src;spikes\\weldments"
    .venv\\Scripts\\python.exe spikes\\weldments\\probe_benchmark_pierce.py
"""

from __future__ import annotations

import asyncio

import pythoncom
import win32com.client as w32

from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter
from solidworks_mcp.adapters.solidworks import sheet_metal as sm
from solidworks_mcp.adapters.solidworks.io import _sw_type_info as sti

NULL = w32.VARIANT(pythoncom.VT_DISPATCH, None)
D3 = r"C:\Users\user\Documents\SolidWorks\weldment benchmark\D3.SLDPRT"


async def legs(adapter) -> dict:
    r = await adapter.get_body_mass_properties()
    return {b["name"]: [round(v, 2) for v in b["center_of_mass_mm"]]
            for b in r.data["bodies"] if "Structural Member1" not in b["name"]}


def profile_points(adapter, feat):
    """The member feature's profile sketch(es) and their points (mm)."""
    found = []
    sub = sm._flag(feat, "GetFirstSubFeature").GetFirstSubFeature()
    while sub is not None:
        sub = sti.flagged(sub, "IFeature")
        kind = sub.GetTypeName2()
        print("   sub-feature", sub.Name, kind)
        if kind == "ProfileFeature":
            sketch = sm._flag(sub.GetSpecificFeature2(), "GetSketchPoints2")
            for p in sketch.GetSketchPoints2() or ():
                p = sti.flagged(p, "ISketchPoint")
                found.append((p, (round(p.X * 1000, 2), round(p.Y * 1000, 2),
                                  round(p.Z * 1000, 2))))
        sub = sub.GetNextSubFeature()
    return found


async def main() -> None:
    adapter = PyWin32Adapter({})
    await adapter.connect()
    await adapter.open_model(D3)
    r = await adapter.add_structural_member(
        "3DSketch1", "Benchmark", "WLDM1C", "WLDM1C",
        [{"segments": ["Line20"], "corner_treatment": "none",
          "align_with_segment": "Line15", "align_axis": "vertical"}])
    name = r.data["feature"]
    print("added", name, await legs(adapter))
    model = sm._flag(adapter.currentModel, "FeatureByName", "ForceRebuild3")
    feat = sm._flag(model.FeatureByName(name), "GetDefinition", "ModifyDefinition")
    points = profile_points(adapter, feat)
    for _p, xyz in points:
        print("   point", xyz)
    # Add a point at the bottom midpoint (0, -36) to the profile sketch.
    sub = sm._flag(feat, "GetFirstSubFeature").GetFirstSubFeature()
    while sub is not None and sti.flagged(sub, "IFeature").GetTypeName2() != "ProfileFeature":
        sub = sti.flagged(sub, "IFeature").GetNextSubFeature()
    sub = sti.flagged(sub, "IFeature")
    model.ClearSelection2(True)
    print("   select sketch", sm._flag(sub, "Select2").Select2(False, 0))
    sm._flag(model, "EditSketch").EditSketch()
    mgr = sm._flag(model.SketchManager, "CreatePoint", "InsertSketch")
    mgr.AddToDB = True
    made = mgr.CreatePoint(0.0, -0.036, 0.0)
    mgr.AddToDB = False
    print("   CreatePoint ->", made is not None)
    mgr.InsertSketch(True)
    model.ForceRebuild3(True)
    feat = sm._flag(model.FeatureByName(name), "GetDefinition", "ModifyDefinition")
    points = profile_points(adapter, feat)
    print("   points now:", [xyz for _p, xyz in points])
    target = next((p for p, xyz in points if xyz[:2] == (0.0, -36.0)), None)
    print("   new point found:", target is not None)
    data = sm._flag(sti.flagged(feat.GetDefinition(), "IStructuralMemberFeatureData"),
                    "AccessSelections", "ReleaseSelectionAccess")
    data.AccessSelections(model, NULL)
    try:
        data.LocateProfilePoint = target
        print("   set LocateProfilePoint ->", feat.ModifyDefinition(data, model, NULL))
    except Exception as exc:  # noqa: BLE001 - probe reports every failure
        print("   FAILED:", repr(exc))
        data.ReleaseSelectionAccess()
    model.ForceRebuild3(True)
    print("after", await legs(adapter))
    await adapter.close_model(False)


asyncio.run(main())
