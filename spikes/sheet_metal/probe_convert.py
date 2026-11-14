"""Probe: Convert to Sheet Metal on a shelled box (phase 4).

An open box: a 100 x 60 x 40 mm block (x -50..50, z -30..30, y 0..40) with a
97 x 57 mm pocket cut 38.5 mm up from y = 0, leaving 1.5 mm walls and a
1.5 mm top at y 38.5..40 (the box opens downwards). Convert it with the top's
outer face fixed (mark 0) and its four outer edges as bends (mark 1), for a
few ReverseThickDir / OverlapType choices; print the feature types, bodies,
box and volume, then flatten.

Closes only the documents it opened.

    $env:PYTHONPATH = "src;spikes\\sheet_metal"
    .venv\\Scripts\\python.exe spikes\\sheet_metal\\probe_convert.py
"""

from __future__ import annotations

import asyncio
import sys

from solidworks_mcp.adapters.base import ExtrusionParameters
from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter
from solidworks_mcp.adapters.solidworks import sheet_metal as sm
from solidworks_mcp.adapters.solidworks.features import _BodyEntityPicker

T = 1.5


def state(a) -> list:
    model = a.currentModel
    bodies = sm._flag(model, "GetBodies2").GetBodies2(0, True) or ()
    out = [len(bodies)]
    if bodies:
        out.append([round(v * 1000, 3) for v in sm._flag(bodies[0], "GetBodyBox").GetBodyBox()])
    out.append(a._sm_volume())
    return out


def types(a) -> list:
    return [(str(f.Name), a._sm_type(f)) for f in a._sm_features()]


async def box(a) -> None:
    assert (await a.create_part()).is_success
    sk = await a.create_sketch("Top")
    assert (await a.add_rectangle(-50, -30, 50, 30)).is_success
    assert (await a.exit_sketch()).is_success
    r = await a.create_extrusion(ExtrusionParameters(depth=40, sketch_name=sk.data))
    assert r.is_success, r.error
    sk = await a.create_sketch("Top")
    assert (await a.add_rectangle(-50 + T, -30 + T, 50 - T, 30 - T)).is_success
    assert (await a.exit_sketch()).is_success
    r = await a.create_cut_extrude(ExtrusionParameters(depth=40 - T, sketch_name=sk.data))
    print("pocket", r.is_success, r.error, state(a))


async def main() -> None:
    a = PyWin32Adapter({})
    await a.connect()
    before = {d["title"] for d in (await a.list_open_documents()).data}
    variants = [(rev, ovl) for rev in (False, True) for ovl in (0,)]
    if len(sys.argv) > 1:
        variants = [(sys.argv[1] == "1", int(sys.argv[2]))]
    bad = "bad" in sys.argv  # bend edges on the open rim, not on the fixed face
    try:
        for reverse, overlap in variants:
            await box(a)
            model = sm._flag(a.currentModel, "ClearSelection2", "ForceRebuild3")
            model.ForceRebuild3(True)
            picker = _BodyEntityPicker(a)
            face = picker.nearest("GetFaces", (0, 0.040, 0))
            edges = [picker.nearest("GetEdges", (x / 1000, 0.040, z / 1000))
                     for x, z in ((0, 30), (0, -30), (50, 0), (-50, 0))]
            if bad:
                edges = [picker.nearest("GetEdges", (x / 1000, 0.0, z / 1000))
                         for x, z in ((0, 30), (0, -30))]
            print("picks", round(face[1], 6), [round(e[1], 6) for e in edges])
            model.ClearSelection2(True)
            ok = [picker.select(face[0], False, 0)]
            ok += [picker.select(e[0], True, 1) for e in edges]
            fm = sm._flag(model.FeatureManager, "InsertConvertToSheetMetal2")
            res = a._attempt(lambda: fm.InsertConvertToSheetMetal2(
                T / 1000, reverse, False, T / 1000, 0.0005, 1, 0.5, overlap, 0.5, False))
            model.ClearSelection2(True)
            model.ForceRebuild3(True)
            print(f"CONVERT reverse={reverse} overlap={overlap} sel={ok} -> {res}")
            print("   ", state(a))
            print("   ", [t for t in types(a) if "Folder" not in t[1] and t[1] not in ("RefPlane", "OriginProfileFeature", "DetailCabinet", "CommentsFolder")])
            # which wall covers the corner: the face on the end wall's outer side (x = 50)
            near = _BodyEntityPicker(a).nearest("GetFaces", (0.050, 0.020, 0.0))
            if near and near[1] < 1e-6:
                print("    x=50 face box", [round(v * 1000, 3) for v in sm._flag(near[0], "GetBox").GetBox()])
            try:
                print("    params", a._sm_parameters())
            except Exception as exc:  # noqa: BLE001
                print("    params failed", exc)
            flat = await a.set_sheet_metal_flat(True)
            print("    flat", flat.is_success, flat.error, state(a))
            await a.set_sheet_metal_flat(False)
    finally:
        for doc in (await a.list_open_documents()).data:
            if doc["title"] not in before:
                a.swApp.CloseDoc(doc["title"])


if __name__ == "__main__":
    asyncio.run(main())
