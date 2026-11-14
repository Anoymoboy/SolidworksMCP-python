"""Probe: forming tools (phase 5): place the Design Library louver, then pattern it.

A 150 x 80 mm plate, 2 mm, a closed base flange on Top. Place the louver at
the centre of its top face (SelectByID2 at the point, as the benchmark did), read
the feature, volumes, bodies and that it still flattens; then a linear
pattern of the form feature (feature mark 4, a plate edge as direction mark 1)
3 x 30 mm, against three louvers' volume.

Closes only the documents it opened.

    $env:PYTHONPATH = "src;spikes\\sheet_metal"
    .venv\\Scripts\\python.exe spikes\\sheet_metal\\probe_forming.py [select4]
"""

from __future__ import annotations

import asyncio
import glob
import math
import sys

import pythoncom
import win32com.client as w
from fastmcp import FastMCP

from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter
from solidworks_mcp.adapters.solidworks import sheet_metal as sm
from solidworks_mcp.adapters.solidworks.features import _BodyEntityPicker
from solidworks_mcp.tools.sheet_metal import register_sheet_metal_tools

LOUVER = glob.glob(r"C:\ProgramData\SOLIDWORKS\SOLIDWORKS *\design library\forming tools\louvers\louver.sldftp")[0]
NULL = w.VARIANT(pythoncom.VT_DISPATCH, None)


def state(a) -> list:
    model = a.currentModel
    bodies = sm._flag(model, "GetBodies2").GetBodies2(0, True) or ()
    out = [len(bodies)]
    if bodies:
        out.append([round(v * 1000, 3) for v in sm._flag(bodies[0], "GetBodyBox").GetBodyBox()])
    out.append(a._sm_volume())
    return out


def fbox(a, feat) -> list:
    """The box of a feature's faces (mm)."""
    sm._flag(feat, "GetFaces")
    lo, hi = [1e9] * 3, [-1e9] * 3
    for f in feat.GetFaces() or ():
        b = sm._flag(f, "GetBox").GetBox()
        lo = [min(lo[i], b[i]) for i in range(3)]
        hi = [max(hi[i], b[i + 3]) for i in range(3)]
    return [round(v * 1000, 2) for v in lo + hi]


def types(a) -> list:
    return [(str(f.Name), a._sm_type(f)) for f in a._sm_top_features()][-5:]


async def main() -> None:
    a = PyWin32Adapter({})
    await a.connect()
    before = {d["title"] for d in (await a.list_open_documents()).data}
    mcp = FastMCP("p")
    await register_sheet_metal_tools(mcp, a, {})
    tools = {t.name: t.fn for t in await mcp.list_tools()}
    try:
        assert (await a.create_part()).is_success
        sk = await a.create_sketch("Top")
        assert (await a.add_rectangle(-75, -40, 75, 40)).is_success
        assert (await a.exit_sketch()).is_success
        r = await tools["create_base_flange"]({"sketch_name": sk.data, "thickness_mm": 2, "bend_radius_mm": 2})
        assert r["status"] == "success", r
        print("plate", state(a), types(a))
        model = sm._flag(a.currentModel, "ClearSelection2", "ForceRebuild3")
        model.ForceRebuild3(True)
        top = state(a)[1][4]  # body max y
        print("top face y", top)
        v0 = a._sm_volume()
        model.ClearSelection2(True)
        if "select4" in sys.argv:
            face = _BodyEntityPicker(a).nearest("GetFaces", (0.0, top / 1000, 0.0))
            print("select4", _BodyEntityPicker(a).select(face[0], False, 0))
        else:
            ext = sm._flag(model.Extension, "SelectByID2")
            print("select", ext.SelectByID2("", "FACE", 0.010, top / 1000, 0.005, False, 0, NULL, 0))
        fm = sm._flag(model.FeatureManager, "InsertFormToolFeature", "FeatureLinearPattern5")
        feat = fm.InsertFormToolFeature(LOUVER, False, 0.0, "", False, True, True, True, False)
        model.ClearSelection2(True)
        model.ForceRebuild3(True)
        name = None if feat is None else str(feat.Name)
        v1 = a._sm_volume()
        print("LOUVER", name, state(a), types(a), "dV", None if v1 is None else round(v1 - v0, 4))
        if feat is not None:
            sm._flag(feat, "GetTypeName2", "GetDefinition")
            print("   type", feat.GetTypeName2(), "faces box", fbox(a, feat))
            d = feat.GetDefinition()
            print("   definition", d)
            for attr in ("FormingToolPath", "Path", "RotationAngle", "Flip", "ConfigurationName"):
                try:
                    print("     ", attr, getattr(d, attr))
                except Exception as exc:  # noqa: BLE001
                    print("     ", attr, "!", type(exc).__name__)
        flat = await a.set_sheet_metal_flat(True)
        print("flat", flat.is_success, flat.error, state(a))
        await a.set_sheet_metal_flat(False)
        if feat is not None:
            # pattern along x: the plate's long edge at z = 40 on the top face
            edge = _BodyEntityPicker(a).nearest("GetEdges", (0.0, top / 1000, 0.040))
            sm._flag(edge[0], "GetStartVertex", "GetEndVertex")
            ends = [sm._flag(v, "GetPoint").GetPoint() for v in (edge[0].GetStartVertex(), edge[0].GetEndVertex())]
            print("edge", round(edge[1], 6), "start->end x", round((ends[1][0] - ends[0][0]) * 1000, 2))
            model.ClearSelection2(True)
            feat = a._sm_first(a._sm_type(feat)) or feat
            sm._flag(feat, "Select2")
            print("sel feat", feat.Select2(False, 4), "edge", _BodyEntityPicker(a).select(edge[0], True, 1))
            pat = fm.FeatureLinearPattern5(3, 0.030, 1, 0.01, "flip" in sys.argv, False, "", "", False, False,
                                           False, False, False, False, False, False, False, False,
                                           0.0, 0.0, False, False)
            model.ClearSelection2(True)
            model.ForceRebuild3(True)
            v2 = a._sm_volume()
            print("   pattern faces box", None if pat is None else fbox(a, pat))
            print("PATTERN", None if pat is None else pat.Name, state(a), types(a),
                  "dV", None if v2 is None else round(v2 - v0, 4), "x3", None if v1 is None else round(3 * (v1 - v0), 4))
            flat = await a.set_sheet_metal_flat(True)
            print("flat", flat.is_success, flat.error, state(a))
            await a.set_sheet_metal_flat(False)
    finally:
        for doc in (await a.list_open_documents()).data:
            if doc["title"] not in before:
                a.swApp.CloseDoc(doc["title"])


if __name__ == "__main__":
    asyncio.run(main())
    print(math.pi)
