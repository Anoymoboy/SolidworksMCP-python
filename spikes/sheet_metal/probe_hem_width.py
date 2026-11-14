"""Probe: hem width (phase 6): a hem stopping short of its edge's ends.

Builds sheet metal benchmark Q6 (Q4's channel, no holes, two 10 mm open inside hems with
gap 1, 1060 Alloy; key 138.13 g, full-width hems 138.41 g) and tries a route
per run:

- ``full``: full-width hems; prints the hem edge's ends, the hem's face box
  and the mass.
- ``data``: reads IHemFeatureData (no offset members exist on SW 2025) and
  sets MiterGap to see it round-trip.
- ``split``: split the edge's end face with a split line at each inset, then
  hem only the middle edge.
- ``cut``: full hem, then a cut of the inset ends of the hem in the folded state.

Closes only the documents it opened.

    $env:PYTHONPATH = "src;spikes\\sheet_metal"
    .venv\\Scripts\\python.exe spikes\\sheet_metal\\probe_hem_width.py full
"""

from __future__ import annotations

import asyncio
import sys
from typing import Any

import pythoncom
import win32com.client as w
from fastmcp import FastMCP

from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter
from solidworks_mcp.adapters.solidworks import sheet_metal as sm
from solidworks_mcp.adapters.solidworks.features import _BodyEntityPicker
from solidworks_mcp.tools import register_tools

NULL = w.VARIANT(pythoncom.VT_DISPATCH, None)
A, B, C, D = 200, 110, 40, 18
INSET = 2.0


def fbox(feat: Any) -> list:
    sm._flag(feat, "GetFaces")
    lo, hi = [1e9] * 3, [-1e9] * 3
    for f in feat.GetFaces() or ():
        b = sm._flag(f, "GetBox").GetBox()
        lo = [min(lo[i], b[i]) for i in range(3)]
        hi = [max(hi[i], b[i + 3]) for i in range(3)]
    return [round(v * 1000, 3) for v in lo + hi]


def edge_ends(a: Any, point: list[float]) -> list:
    edge = a._sm_edges([point])[0]
    sm._flag(edge, "GetStartVertex", "GetEndVertex")
    return [
        [round(v * 1000, 3) for v in sm._flag(x, "GetPoint").GetPoint()]
        for x in (edge.GetStartVertex(), edge.GetEndVertex())
    ]


async def part(t: dict, a: Any) -> None:
    assert (await a.create_part()).is_success
    sketch = await a.create_sketch("Front")
    for p, q in (((C, B), (0, B)), ((0, B), (0, 0)), ((0, 0), (C, 0))):
        assert (await a.add_line(p[0], p[1], q[0], q[1])).is_success
    assert (await a.exit_sketch()).is_success
    base = await t["create_base_flange"](
        {"sketch_name": sketch.data, "thickness_mm": 1.2, "bend_radius_mm": 1.0,
         "depth_mm": A, "k_factor": 0.32}
    )
    assert base["status"] == "success", base
    k = 2.2 * (1 - 0.7071067811865476)
    for z in (0, A):
        chain = [[C / 2, 0, z], [k, k, z], [0, B / 2, z], [k, B - k, z], [C / 2, B, z]]
        end = await t["add_miter_flange"](
            {"edge_points_mm": chain, "profile_mm": [[C, 0, z], [C, D, z]],
             "gap_mm": 0.5, "trim_side_bends": True}
        )
        assert end["status"] == "success", end
    assert (await t["create_sketch"]({"plane": "Right"}))["status"] == "success"
    lo, hi = -50.0, -30.0
    pts = [(lo + 2.5, 30), (hi - 2.5, 30), (hi, 35), (hi, 65),
           (hi - 2.5, 70), (lo + 2.5, 70), (lo, 65), (lo, 35)]
    for i, p in enumerate(pts):
        q = pts[(i + 1) % len(pts)]
        assert (await t["add_line"]({"x1": p[0], "y1": p[1], "x2": q[0], "y2": q[1]}))["status"] == "success"
    await t["exit_sketch"]()
    cut = await t["create_cut_extrude"]({"depth": 10, "end_condition": "ThroughAll"})
    assert cut["status"] == "success", cut


async def hem(t: dict, z: float, y: float = B / 2) -> dict:
    r = await t["add_hem"](
        {"edge_points_mm": [[D, y, z]], "hem_type": "open", "length_mm": 10,
         "gap_mm": 1.0, "position": "inside"}
    )
    print("hem", z, r["status"], r.get("message"), (r.get("data") or {}).get("features"))
    return r


async def grams(t: dict) -> float:
    assert (await t["set_material"]({"material_name": "1060 Alloy"}))["status"] == "success"
    m = await t["get_mass_properties"]()
    return round(m["mass_properties"]["mass"]["value"] * 1000, 3)


async def miter(t: dict, a: Any, gap: float) -> None:
    """Closed hems on two adjacent edges of a 100 x 60 x 1.2 plate, one feature."""
    import solidworks_mcp.adapters.solidworks.sheet_metal as smod
    assert (await a.create_part()).is_success
    sk = await a.create_sketch("Top")
    assert (await a.add_rectangle(-50, -30, 50, 30)).is_success
    assert (await a.exit_sketch()).is_success
    r = await t["create_base_flange"]({"sketch_name": sk.data, "thickness_mm": 1.2, "bend_radius_mm": 1})
    assert r["status"] == "success", r
    box = a._sm_body_box()
    print("plate", box, a._sm_volume())
    top = box[4]
    if gap:
        orig = smod.SolidWorksSheetMetalMixin.add_hem if hasattr(smod, "SolidWorksSheetMetalMixin") else None
        print("patching miter gap", gap, orig is not None)
    edges = [[0, top, -30], [50, top, 0]]
    model = sm._flag(a.currentModel, "ClearSelection2")
    found = a._sm_edges(edges)
    v0 = a._sm_volume()
    model.ClearSelection2(True)
    for i, e in enumerate(found):
        e.Select4(i > 0, NULL)
    fm = sm._flag(model.FeatureManager, "InsertSheetMetalHem2")
    feat = fm.InsertSheetMetalHem2(1, 0, False, 0.006, 0.0, 0.0, 0.001, gap / 1000,
                                   a._sm_part_allowance(), True, 1, 0, True, 0.5, 0.0, 0.0)
    model.ClearSelection2(True)
    sm._flag(a.currentModel, "ForceRebuild3").ForceRebuild3(True)
    print("hem", feat is not None, "dv", (a._sm_volume() or 0) - (v0 or 0), a._sm_body_box())
    if feat is not None:
        print("  MiterGap", sm._flag(feat, "GetDefinition").GetDefinition().MiterGap)
        print("  faces box", fbox(feat))


async def main(route: str) -> None:
    a = PyWin32Adapter({})
    await a.connect()
    mcp = FastMCP("p")
    await register_tools(mcp, a, {})
    t = {tool.name: tool.fn for tool in await mcp.list_tools()}
    try:
        if route == "miter":
            await miter(t, a, float(sys.argv[2]) if len(sys.argv) > 2 else 0.0)
            return
        await part(t, a)
        print("edge z=1.2", edge_ends(a, [D, B / 2, 1.2]))
        print("edge z=A-1.2", edge_ends(a, [D, B / 2, A - 1.2]))
        print("box", a._sm_body_box(), "vol", a._sm_volume())
        if route == "full":
            for z in (1.2, A - 1.2):
                r = await hem(t, z)
                feat = a._sm_latest("Hem") if hasattr(a, "_sm_latest") else None
                print("  hem face box", fbox(feat) if feat else None,
                      "dv", r["data"]["volume_after_mm3"] - r["data"]["volume_before_mm3"])
            print("box", a._sm_body_box())
            print("MASS", await grams(t))
        elif route == "data":
            await hem(t, 1.2)
            feat = a._sm_latest("Hem")
            data = sm._flag(feat, "GetDefinition").GetDefinition()
            for p in ("Angle", "BendPosition", "GapDistance", "Length", "MiterGap",
                      "Radius", "ReverseDirection", "Type", "UseDefaultBendAllowance"):
                try:
                    print(" ", p, getattr(data, p))
                except Exception as exc:  # noqa: BLE001
                    print(" ", p, "!", exc)
            data.MiterGap = 0.0007
            print("  modify", sm._flag(feat, "ModifyDefinition").ModifyDefinition(data, a.currentModel, NULL))
            print("  MiterGap after", sm._flag(a._sm_latest("Hem"), "GetDefinition").GetDefinition().MiterGap)
        elif route == "split":
            model = sm._flag(a.currentModel, "ClearSelection2", "InsertSplitLineProject")
            (ends,) = [edge_ends(a, [D, B / 2, 1.2])]
            y0, y1 = ends[0][1] + INSET, ends[1][1] - INSET
            for z in (0.0, A - 1.2):
                assert (await t["create_sketch"]({"plane": "Right"}))["status"] == "success"
                for y in (y0, y1):  # Right plane: sketch x = -z, sketch y = y
                    line = {"x1": -(z - 1), "y1": y, "x2": -(z + 2.2), "y2": y}
                    assert (await t["add_line"](line))["status"] == "success"
                await t["exit_sketch"]()
                sketch = a._sm_latest("ProfileFeature")
                model.ClearSelection2(True)
                print("  sel sketch", sm._flag(sketch, "Select2").Select2(False, 4))
                ext = sm._flag(model.Extension, "SelectByID2")
                print("  sel face", ext.SelectByID2("", "FACE", D / 1000, B / 2000, (z + 0.6) / 1000, True, 1, NULL, 0))
                model.InsertSplitLineProject(False, False)
                model.ClearSelection2(True)
                print("  split", [(str(f.Name), a._sm_type(f)) for f in a._sm_top_features()][-3:])
            print("middle edge", edge_ends(a, [D, B / 2, 1.2]))
            for z in (1.2, A - 1.2):
                r = await hem(t, z)
                if r["status"] == "success":
                    print("  dv", r["data"]["volume_after_mm3"] - r["data"]["volume_before_mm3"])
            print("box", a._sm_body_box())
            print("MASS", await grams(t))
            flat = await t["set_sheet_metal_flat"]({"flat": True})
            print("flat", flat["status"], flat.get("message"), a._sm_body_box())
        elif route == "cut":
            for z in (1.2, A - 1.2):
                await hem(t, z)
            ends = [[18.0, 18.354], [18.0, 91.646]]
            model = sm._flag(a.currentModel, "ClearSelection2", "ForceRebuild3")
            for start, depth in ((1.2, 3.0), (A - 1.2 - 3.8, 3.8)):
                assert (await t["create_sketch"]({"plane": "Front"}))["status"] == "success"
                for ya, yb in ((ends[0][1], ends[0][1] + INSET), (ends[1][1] - INSET, ends[1][1])):
                    rect = {"x1": 4, "y1": ya, "x2": D + 1, "y2": yb}
                    assert (await t["add_rectangle"](rect))["status"] == "success"
                await t["exit_sketch"]()
                sketch = a._sm_latest("ProfileFeature")
                model.ClearSelection2(True)
                sm._flag(sketch, "Select2").Select2(False, 0)
                fm = sm._flag(model.FeatureManager, "FeatureCut4")
                v0 = a._sm_volume()
                feat = fm.FeatureCut4(
                    True, False, False, 0, 0, depth / 1000, 0.0, False, False, False,
                    False, 0.0, 0.0, False, False, False, False, False, True, True,
                    False, False, False, 3, start / 1000, False, True,
                )
                model.ClearSelection2(True)
                model.ForceRebuild3(True)
                print("  cut", feat is not None, "dv", (a._sm_volume() or 0) - (v0 or 0))
            print("box", a._sm_body_box())
            print("MASS", await grams(t))
            flat = await t["set_sheet_metal_flat"]({"flat": True})
            print("flat", flat["status"], flat.get("message"))
        else:
            print("route not written yet:", route)
    finally:
        model = a.currentModel
        if model is not None:
            title = str(sm._flag(model, "GetTitle").GetTitle())
            sm._flag(a.swApp, "CloseDoc").CloseDoc(title)
        await a.disconnect()


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1] if len(sys.argv) > 1 else "full"))
