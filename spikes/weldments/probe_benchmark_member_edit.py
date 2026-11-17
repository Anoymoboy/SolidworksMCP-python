"""Probe (weldment-full-benchmark-gaps D5, D6) on the benchmark's D3 part.

D6: add two aligned legs (benchmark Q17), then rotate them 180 degrees through
IStructuralMemberFeatureData, trying each way of committing the groups:
  a. data.Groups = array, then ModifyDefinition
  b. data.ISetGroups(count, array), then ModifyDefinition
  c. edit the live group objects only, then ModifyDefinition
D5: read LocateProfilePoint on the feature data and on each group.

    $env:PYTHONPATH = "src;spikes\\weldments"
    .venv\\Scripts\\python.exe spikes\\weldments\\probe_benchmark_member_edit.py
"""

from __future__ import annotations

import asyncio
import math

import pythoncom
import win32com.client as w32
from spike_weldment import dispatch_array

from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter
from solidworks_mcp.adapters.solidworks import sheet_metal as sm
from solidworks_mcp.adapters.solidworks.io import _sw_type_info as sti

NULL = w32.VARIANT(pythoncom.VT_DISPATCH, None)
D3 = r"C:\Users\user\Documents\SolidWorks\weldment benchmark\D3.SLDPRT"


async def legs(adapter) -> dict:
    r = await adapter.get_body_mass_properties()
    return {b["name"]: [round(v, 2) for v in b["center_of_mass_mm"]]
            for b in r.data["bodies"] if "Structural Member1" not in b["name"]}


def open_data(adapter, name):
    model = sm._flag(adapter.currentModel, "FeatureByName", "ForceRebuild3")
    feat = sm._flag(model.FeatureByName(name), "GetDefinition", "ModifyDefinition")
    data = sti.flagged(feat.GetDefinition(), "IStructuralMemberFeatureData")
    data = sm._flag(data, "AccessSelections", "ReleaseSelectionAccess", "ISetGroups",
                    "GetGroupsCount")
    data.AccessSelections(model, NULL)
    return model, feat, data


def describe_point(adapter, point):
    if point is None:
        return None
    out = {}
    for iface in ("ISketchPoint", "IVertex", "IRefPoint", "IFeature"):
        p = sti.flagged(point, iface)
        for attr in ("X", "Y", "Z", "Name", "GetTypeName2", "GetPoint"):
            val = adapter._attempt(lambda p=p, a=attr: getattr(p, a), default=None)
            if callable(val):
                val = adapter._attempt(val, default=None)
            if val is not None:
                out[f"{iface}.{attr}"] = val
    return out


def try_way(adapter, name, way):
    model, feat, data = open_data(adapter, name)
    groups = list(data.Groups or ())
    point = adapter._attempt(lambda: data.LocateProfilePoint, default=None)
    print(f"  [{way}] groups={len(groups)} data.LocateProfilePoint=",
          describe_point(adapter, point))
    for g in groups:
        g = sti.flagged(g, "IStructuralMemberGroup")
        print("    group Angle", round(math.degrees(g.Angle), 1),
              "LocateProfilePoint", repr(adapter._attempt(
                  lambda g=g: g.LocateProfilePoint, default="<raised>")))
        g.Angle = math.pi
    try:
        if way == "a":
            data.Groups = dispatch_array(groups)
        elif way == "b":
            print("    ISetGroups ->", data.ISetGroups(len(groups), dispatch_array(groups)))
        ok = feat.ModifyDefinition(data, model, NULL)
        print(f"    ModifyDefinition -> {ok}")
        _m, _f, again = open_data(adapter, name)
        print("    angles read back:", [round(math.degrees(
            sti.flagged(g, "IStructuralMemberGroup").Angle), 1)
            for g in again.Groups or ()])
        again.ReleaseSelectionAccess()
    except Exception as exc:  # noqa: BLE001 - probe reports every failure
        print(f"    FAILED: {exc!r}")
        data.ReleaseSelectionAccess()
    model.ForceRebuild3(True)


async def main() -> None:
    adapter = PyWin32Adapter({})
    await adapter.connect()
    for way in ("c",):
        await adapter.open_model(D3)
        r = await adapter.add_structural_member(
            "3DSketch1", "Benchmark", "WLDM1C short-side pierce", "WLDM1C-PP",
            [{"segments": ["Line20"], "corner_treatment": "none",
              "align_with_segment": "Line15", "align_axis": "vertical"},
             {"segments": ["Line19"], "corner_treatment": "none",
              "align_with_segment": "Line8", "align_axis": "vertical"}])
        print(way, "added", r.status, r.error, (r.data or {}).get("feature"))
        before = await legs(adapter)
        try_way(adapter, r.data["feature"], way)
        print("   before", before)
        print("   after ", await legs(adapter))
        await adapter.close_model(False)


asyncio.run(main())
