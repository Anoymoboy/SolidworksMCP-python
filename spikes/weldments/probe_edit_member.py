"""Probe: edit a structural member, and change one corner (phase 3).

edit: the 500 x 300 frame, mitred, in square tube 2 x 2 x 0.25. Through
``IStructuralMemberFeatureData`` + ``ModifyDefinition``:
  1. size: ``ConfigurationName`` = "3 x 3 x 0.25"
  2. profile: ``WeldmentProfilePath`` = rectangular tube, its first size
  3. group: ``CornerTreatmentType`` / ``ApplyCornerTreatment`` off, gap, angle
Each prints the member box sizes and cut list lengths.

corners: the same frame; ``IFeatureManager.GetCornerManagementFolders``,
each folder's ``Type`` and corner treatments, each corner's data. Then set
one corner's trim type and weld gap and commit through the corner's feature.

    $env:PYTHONPATH = "src;spikes\\weldments"
    .venv\\Scripts\\python.exe spikes\\weldments\\probe_edit_member.py edit|corners
"""

from __future__ import annotations

import asyncio
import sys
import time

import pythoncom
import win32com.client as w32
from spike_weldment import dispatch_array, op

from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter
from solidworks_mcp.adapters.solidworks import sheet_metal as sm

NULL = w32.VARIANT(pythoncom.VT_DISPATCH, None)
TUBE = ("ansi inch", "square tube", "2 x 2 x 0.25")
RECT = r"C:\ProgramData\SOLIDWORKS\SOLIDWORKS 2025\weldment profiles\ansi inch\rectangular tube.sldlfp"
FRAME = [([0, 0, 0], [500, 0, 0]), ([500, 0, 0], [500, 300, 0]),
         ([500, 300, 0], [0, 300, 0]), ([0, 300, 0], [0, 0, 0])]


async def frame(adapter) -> str:
    assert (await adapter.create_part()).is_success
    assert (await adapter.create_3d_sketch()).is_success
    for a, b in FRAME:
        await adapter.add_3d_line(a, b)
    await adapter.exit_sketch()
    r = await adapter.add_structural_member(
        "3DSketch1", *TUBE, [{"segments": ["Line1", "Line2", "Line3", "Line4"]}])
    assert r.is_success, r.error
    return r.data["feature"]


def boxes(adapter):
    bodies = sm._flag(adapter.currentModel, "GetBodies2").GetBodies2(0, True) or ()
    out = []
    for b in bodies:
        x = sm._flag(b, "GetBodyBox").GetBodyBox()
        out.append(tuple(round((x[i + 3] - x[i]) * 1000, 2) for i in range(3)))
    return sorted(out)


async def lengths(adapter):
    cut = await adapter.get_cut_list_properties()
    if not cut.is_success:
        return cut.error
    return [(c["body_count"], c["properties"].get("LENGTH", {}).get("resolved"),
             c["properties"].get("DESCRIPTION", {}).get("resolved"))
            for c in cut.data["cut_lists"]]


def edit(adapter, name, change):
    model = sm._flag(adapter.currentModel, "FeatureByName", "ForceRebuild3")
    feat = sm._flag(model.FeatureByName(name), "GetDefinition", "ModifyDefinition")
    data = sm._flag(feat.GetDefinition(), "AccessSelections", "ReleaseSelectionAccess")
    data.AccessSelections(model, NULL)
    try:
        before = {"path": data.WeldmentProfilePath, "config": data.ConfigurationName}
        change(data)
        ok = feat.ModifyDefinition(data, model, NULL)
    except Exception:
        data.ReleaseSelectionAccess()
        raise
    model.ForceRebuild3(True)
    return {"before": before, "ok": ok}


def set_size(data):
    data.ConfigurationName = "3 x 3 x 0.25"


def set_profile(data):
    data.WeldmentProfilePath = RECT
    data.ConfigurationName = "3 x 2 x 0.25"


def set_groups(data):
    groups = list(data.Groups)
    for g in groups:
        g.ApplyCornerTreatment = False
        g.Angle = 0.5235987756  # 30 deg
    data.Groups = dispatch_array(groups)


def set_gap(data):
    groups = list(data.Groups)
    for g in groups:
        g.GapWithinGroup = 0.005
    data.Groups = dispatch_array(groups)


async def probe_edit(adapter):
    for label, change in (("size", set_size), ("profile", set_profile),
                          ("no corner + 30deg", set_groups), ("gap 5", set_gap)):
        name = await frame(adapter)
        r = op(adapter, "edit", lambda: edit(adapter, name, change))
        time.sleep(0.3)
        print("EDIT", label, r, op(adapter, "b", lambda: boxes(adapter))[:2], await lengths(adapter))
        await adapter.close_model(False)


def read_corners(adapter):
    fm = sm._flag(adapter.currentModel.FeatureManager, "GetCornerManagementFolders")
    folders = fm.GetCornerManagementFolders() or ()
    out = []
    for folder in folders:
        f = sm._flag(folder, "GetSpecificFeature2", "Name", "GetTypeName2")
        spec = adapter._attempt(lambda: f.GetSpecificFeature2())
        sm._flag(spec, "GetCornerTreatments", "GetCornerTreatmentCount")
        info = {"name": adapter._attempt(lambda: folder.Name),
                "type_name": adapter._attempt(lambda: f.GetTypeName2()),
                "type": adapter._attempt(lambda: spec.Type),
                "count": adapter._attempt(lambda: spec.GetCornerTreatmentCount())}
        corners = []
        for c in adapter._attempt(lambda: spec.GetCornerTreatments()) or ():
            sm._flag(c, "GetFeature", "GetCornerGroupMembers", "AccessSelections")
            corner = {}
            for n in ("CornerType", "IgnoreCornerTreatment", "AllowExtension",
                      "CornerTreatmentTrimType", "WeldTrimGap", "PlanarTrimOption"):
                corner[n] = adapter._attempt(lambda n=n: getattr(c, n))
            feat = adapter._attempt(lambda: c.GetFeature())
            corner["feature"] = adapter._attempt(lambda: feat.Name)
            members = adapter._attempt(lambda: c.GetCornerGroupMembers())
            corner["members"] = None if members is None else len(members)
            corners.append(corner)
        info["corners"] = corners
        out.append(info)
    return out


def edit_corner(adapter, trim_type, gap):
    fm = sm._flag(adapter.currentModel.FeatureManager, "GetCornerManagementFolders")
    model = sm._flag(adapter.currentModel, "ForceRebuild3")
    results = {}
    for folder in fm.GetCornerManagementFolders() or ():
        spec = sm._flag(sm._flag(folder, "GetSpecificFeature2").GetSpecificFeature2(),
                        "GetCornerTreatments")
        corners = list(spec.GetCornerTreatments() or ())
        if not corners:
            continue
        c = sm._flag(corners[0], "GetFeature", "AccessSelections", "ReleaseSelectionAccess")
        feat = sm._flag(c.GetFeature(), "ModifyDefinition", "GetDefinition")
        for route in ("data_on_corner", "definition_of_feature"):
            try:
                target = c if route == "data_on_corner" else sm._flag(
                    feat.GetDefinition(), "AccessSelections", "ReleaseSelectionAccess")
                adapter._attempt(lambda: target.AccessSelections(adapter.currentModel, NULL))
                target.CornerTreatmentTrimType = trim_type
                target.WeldTrimGap = gap
                ok = feat.ModifyDefinition(target, adapter.currentModel, NULL)
                results[route] = ok
                if ok:
                    break
            except Exception as exc:  # noqa: BLE001
                results[route] = repr(exc)[:120]
        break
    model.ForceRebuild3(True)
    return results


async def probe_corners(adapter):
    await frame(adapter)
    print("CORNERS", op(adapter, "r", lambda: read_corners(adapter)))
    await adapter.close_model(False)
    for trim_type in (0, 1, 2, 3):
        await frame(adapter)
        r = op(adapter, "e", lambda: edit_corner(adapter, trim_type, 0.002))
        time.sleep(0.3)
        print("CORNER EDIT trim", trim_type, r, op(adapter, "b", lambda: boxes(adapter)),
              await lengths(adapter))
        await adapter.close_model(False)


async def main() -> None:
    adapter = PyWin32Adapter({})
    await adapter.connect()
    if "edit" in sys.argv[1:]:
        await probe_edit(adapter)
    if "corners" in sys.argv[1:]:
        await probe_corners(adapter)


if __name__ == "__main__":
    asyncio.run(main())
