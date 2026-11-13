"""Probe: closed corner, jog and sketched bend (phase 2).

1. Closed corner: a 60 x 40 x 2 plate with 20 mm edge flanges on the y=+20
   and x=+30 edges leaves an open corner at (30, 20). List the faces near it,
   select one flange's end face, ``IModelDoc2.InsertSheetMetalClosedCorner``,
   then set type/gap through ``IClosedCornerFeatureData``. Check: one body,
   volume up.
2. Jog: a 100 x 40 x 2 plate, a line across it at x = 0 sketched on its face,
   fixed face at x = -25, ``InsertSheetMetalJog`` 90 deg, 10 mm outside
   offset. Check: two more bends, the body's z extent grows by about 10 mm.
3. Sketched bend: same plate, ``IFeatureManager.InsertSheetMetal3dBend``
   90 deg about the line at x = 0. Check: one more bend, volume unchanged.

Run from the repo root with SolidWorks open and idle::

    $env:PYTHONPATH = "src;spikes\\sheet_metal"
    .venv\\Scripts\\python.exe spikes\\sheet_metal\\probe_corner_jog_bend.py
"""

from __future__ import annotations

import asyncio
import math
import time
import sys

from fastmcp import FastMCP
from probe_bend_calculation import body_box

from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter
from solidworks_mcp.adapters.solidworks import sheet_metal as sm
from solidworks_mcp.adapters.solidworks.features import (
    _BodyEntityPicker,
    _feature_count,
)
from solidworks_mcp.tools import register_tools


def op(adapter, name, fn):
    r = adapter._handle_com_operation(name, fn)
    return r.data if r.is_success else {"error": r.error}


def bends(adapter) -> int:
    return sum(1 for f in adapter._sm_features() if adapter._sm_type(f) in sm._BEND_TYPES)


def raw_box(adapter) -> list:
    """[xmin, ymin, zmin, xmax, ymax, zmax] of the first body, mm."""
    model = adapter.currentModel
    body = sm._flag(sm._flag(model, "GetBodies2").GetBodies2(0, True)[0], "GetBodyBox")
    return [round(v * 1000, 4) for v in body.GetBodyBox()]


def summary(adapter) -> dict:
    model = adapter.currentModel
    bodies = sm._flag(model, "GetBodies2").GetBodies2(0, True) or ()
    return {
        "bodies": len(bodies),
        "volume_mm3": adapter._sm_volume(),
        "box": body_box(adapter) if bodies else None,
        "bends": bends(adapter),
        "types": [adapter._sm_type(f) for f in adapter._sm_features()][-6:],
    }


async def plate(adapter, t, x0, y0, x1, y1) -> None:
    assert (await adapter.create_part()).is_success
    sketch = await adapter.create_sketch("Front")
    assert (await adapter.add_rectangle(x0, y0, x1, y1)).is_success
    assert (await adapter.exit_sketch()).is_success
    r = await t["create_base_flange"](
        {"sketch_name": sketch.data, "thickness_mm": 2, "bend_radius_mm": 2}
    )
    assert r["status"] == "success", r


def faces_near(adapter, point_mm) -> list:
    picker = _BodyEntityPicker(adapter)
    target = tuple(v / 1000 for v in point_mm)
    out = []
    for face in picker.entities("GetFaces"):
        sm._flag(face, "GetClosestPointOn", "GetArea", "Normal")
        c = list(face.GetClosestPointOn(*target))[:3]
        d = math.dist(c, target) * 1000
        if d < 4:
            normal = adapter._attempt(lambda f=face: list(f.Normal))
            out.append(
                {
                    "face": face,
                    "d": round(d, 3),
                    "area": round(face.GetArea() * 1e6, 2),
                    "normal": [round(n, 3) for n in normal or []],
                    "closest": [round(v * 1000, 2) for v in c],
                }
            )
    return out


def closed_corner(adapter, end_face_hint) -> dict:
    def _op():
        model = sm._flag(
            adapter.currentModel, "ClearSelection2", "InsertSheetMetalClosedCorner"
        )
        near = faces_near(adapter, end_face_hint)
        info = {"near": [{k: v for k, v in n.items() if k != "face"} for n in near]}
        # The flange end faces are small (2 x ~20 mm): try each small face.
        small = sorted((n for n in near if n["area"] < 60), key=lambda n: n["d"])
        picker = _BodyEntityPicker(adapter)
        tried = []
        for cand in small:
            before = _feature_count(adapter)
            model.ClearSelection2(True)
            picker.select(cand["face"], False, 0)
            model.InsertSheetMetalClosedCorner()
            built = _feature_count(adapter) > before
            tried.append({"closest": cand["closest"], "area": cand["area"], "built": built})
            if built:
                feature = adapter._sm_latest_any()
                info["feature"] = feature
                break
        info["tried"] = tried
        return info

    return op(adapter, "probe_closed_corner", _op)


def latest_any(adapter):
    finder = sm._flag(adapter.currentModel, "FeatureByPositionReverse")
    for i in range(6):
        f = finder.FeatureByPositionReverse(i)
        if f is None:
            break
        kind = sm._flag(f, "GetTypeName2").GetTypeName2()
        if kind not in ("FlatPattern",):
            return f, kind
    return None, None


def edit_closed_corner(adapter, corner_type, gap_mm) -> dict:
    def _op():
        model = adapter.currentModel
        feature, kind = latest_any(adapter)
        sm._flag(feature, "GetDefinition", "ModifyDefinition")
        data = sm._flag(feature.GetDefinition(), "AccessSelections", "ReleaseSelectionAccess")
        before = {
            "kind": kind,
            "type": adapter._attempt(lambda: data.CornerType),
            "gap": adapter._attempt(lambda: data.GapDistance),
            "ratio": adapter._attempt(lambda: data.OverlapUnderlapRatio),
            "open_bend": adapter._attempt(lambda: data.OpenBendRegion),
        }
        data.AccessSelections(model, sm._null_callout())
        data.CornerType = corner_type
        data.GapDistance = gap_mm / 1000
        ok = feature.ModifyDefinition(data, model, sm._null_callout())
        sm._flag(model, "ForceRebuild3").ForceRebuild3(True)
        return {"before": before, "modify_ok": ok}

    return op(adapter, "probe_edit_corner", _op)


def line_sketch_on_face(adapter, face_point_mm, a_mm, b_mm) -> object:
    """Sketch a line from a to b (model mm) on the face through face_point."""
    model = sm._flag(
        adapter.currentModel, "InsertSketch2", "GetActiveSketch2", "ClearSelection2"
    )
    picker = _BodyEntityPicker(adapter)
    face, _ = picker.nearest("GetFaces", tuple(v / 1000 for v in face_point_mm))
    model.ClearSelection2(True)
    picker.select(face, False, 0)
    model.InsertSketch2(True)
    sketch = model.GetActiveSketch2()
    transform = sketch.ModelToSketchTransform
    maths = sm._flag(adapter.swApp.GetMathUtility(), "CreatePoint")

    def to_sketch(p):
        pt = sm._flag(maths.CreatePoint(sm._double_array([v / 1000 for v in p])), "MultiplyTransform")
        return list(pt.MultiplyTransform(transform).ArrayData)

    a, b = to_sketch(a_mm), to_sketch(b_mm)
    sm._flag(model.SketchManager, "CreateLine").CreateLine(a[0], a[1], 0, b[0], b[1], 0)
    model.InsertSketch2(True)
    model.ClearSelection2(True)
    return adapter._sm_latest("ProfileFeature")


def select_sketch_and_face(adapter, sketch, sketch_mark, face_point_mm, face_mark,
                           face_first=False):
    model = sm._flag(adapter.currentModel, "ClearSelection2")
    model.ClearSelection2(True)
    picker = _BodyEntityPicker(adapter)
    ext = sm._flag(model.Extension, "SelectByID2")
    name = sketch.Name
    segs = adapter._attempt(
        lambda: len(sm._flag(sm._flag(sketch, "GetSpecificFeature2").GetSpecificFeature2(),
                             "GetSketchSegments").GetSketchSegments() or ())
    )
    face, _ = picker.nearest("GetFaces", tuple(v / 1000 for v in face_point_mm))
    sm._flag(face, "GetClosestPointOn")
    x, y, z = list(face.GetClosestPointOn(*(v / 1000 for v in face_point_mm)))[:3]

    def pick_sketch(append):
        return ext.SelectByID2(name, "SKETCH", 0, 0, 0, append, sketch_mark,
                               sm._null_callout(), 0)

    def pick_face(append):
        return ext.SelectByID2("", "FACE", x, y, z, append, face_mark,
                               sm._null_callout(), 0)

    if face_first:
        oks = (pick_face(False), pick_sketch(True))
    else:
        oks = (pick_sketch(False), pick_face(True))
    count = sm._flag(model.SelectionManager, "GetSelectedObjectCount2")
    print("   sketch", name, "segments", segs, "face at",
          [round(v * 1000, 3) for v in (x, y, z)], oks,
          "selected:", count.GetSelectedObjectCount2(-1))
    return all(oks)


def jog(adapter, marks, dim_pos, bend_pos, face_first=False) -> dict:
    def _op():
        model = sm._flag(adapter.currentModel, "InsertSheetMetalJog")
        sketch = line_sketch_on_face(adapter, [0, 0, 0], [0, -20, 0], [0, 20, 0])
        before = _feature_count(adapter)
        select_sketch_and_face(adapter, sketch, marks[0], [-25, 0, 0], marks[1],
                               face_first)
        result = model.InsertSheetMetalJog(
            math.pi / 2, 0.002, 0.010, False, True, dim_pos, bend_pos
        )
        sm._flag(model, "ForceRebuild3").ForceRebuild3(True)
        return {
            "returned": str(result),
            "built": _feature_count(adapter) > before,
            "latest": latest_any(adapter)[1],
        }

    return op(adapter, "probe_jog", _op)


def sketched_bend(adapter, marks, bend_pos, face_first=False, allowance=True) -> dict:
    def _op():
        model = adapter.currentModel
        sketch = line_sketch_on_face(adapter, [0, 0, 0], [0, -20, 0], [0, 20, 0])
        before = _feature_count(adapter)
        select_sketch_and_face(adapter, sketch, marks[0], [-25, 0, 0], marks[1],
                               face_first)
        manager = sm._flag(model.FeatureManager, "InsertSheetMetal3dBend")
        feature = manager.InsertSheetMetal3dBend(
            math.pi / 2, True, 0.002, False, bend_pos,
            adapter._sm_part_allowance() if allowance else sm._null_callout(),
        )
        sm._flag(model, "ForceRebuild3").ForceRebuild3(True)
        return {
            "returned": None if feature is None else feature.Name,
            "built": _feature_count(adapter) > before,
            "latest": latest_any(adapter)[1],
        }

    return op(adapter, "probe_sketched_bend", _op)


async def main() -> None:
    which = set(sys.argv[1:]) or {"corner", "jog", "bend"}
    adapter = PyWin32Adapter({})
    await adapter.connect()
    adapter._sm_latest_any = lambda: latest_any(adapter)[0]
    mcp = FastMCP("probe")
    await register_tools(mcp, adapter, {})
    t = {tool.name: tool.fn for tool in await mcp.list_tools()}

    if "corner" in which:
        await plate(adapter, t, -30, -20, 30, 20)
        for point in ([0, 20, 0], [30, 0, 0]):
            r = await t["add_edge_flange"]({"edge_points_mm": [point], "length_mm": 20})
            print("flange", point, r["status"], r.get("message"))
        start = op(adapter, "s", lambda: summary(adapter))
        print("CORNER before:", start)
        # Near the corner, halfway up the flanges (they rise from z = 0).
        for hint in ([30, 21, -10], [30, 21, 10], [31, 20, -10], [31, 20, 10]):
            info = closed_corner(adapter, hint)
            info.pop("feature", None)
            print("CORNER try at", hint, info)
            if any(x["built"] for x in info.get("tried", [])):
                break
        print("CORNER after:", op(adapter, "s", lambda: summary(adapter)))
        print("CORNER edit butt gap 0.1:", edit_closed_corner(adapter, 1, 0.1))
        print("CORNER after edit:", op(adapter, "s", lambda: summary(adapter)))
        await t["close_model"]({"save": False})

    if "cornergeom" in which:
        def corner_faces():
            picker = _BodyEntityPicker(adapter)
            out = []
            for face in picker.entities("GetFaces"):
                sm._flag(face, "GetBox", "GetArea")
                box = [round(v * 1000, 3) for v in face.GetBox()]
                # anything touching the corner region x>20, y>10
                if box[3] > 20 and box[4] > 10 and face.GetArea() * 1e6 < 400:
                    out.append((box, round(face.GetArea() * 1e6, 2)))
            return sorted(out)

        for corner_type, gap in ((None, None), (1, 0.1), (2, 0.1), (3, 0.1)):
            await plate(adapter, t, -30, -20, 30, 20)
            for point in ([0, 20, 0], [30, 0, 0]):
                await t["add_edge_flange"]({"edge_points_mm": [point], "length_mm": 20})
            v0 = adapter._handle_com_operation("v", adapter._sm_volume).data
            if corner_type is None:
                print("OPEN volume", v0)
                for f in op(adapter, "f", corner_faces):
                    print("   ", f)
            else:
                closed_corner(adapter, [30, 21, 10])
                print(f"type {corner_type} gap {gap}:",
                      edit_closed_corner(adapter, corner_type, gap)["modify_ok"])
                v1 = adapter._handle_com_operation("v", adapter._sm_volume).data
                print("   volume", v0, "->", v1, "added", round(v1 - v0, 4))
                for f in op(adapter, "f", corner_faces):
                    print("   ", f)
            await t["close_model"]({"save": False})

    if "bendallow" in which:
        # Does InsertSheetMetal3dBend take the part's allowance (BD 3.5)?
        assert (await adapter.create_part()).is_success
        sk = await adapter.create_sketch("Front")
        assert (await adapter.add_rectangle(-50, -20, 50, 20)).is_success
        assert (await adapter.exit_sketch()).is_success
        r = await t["create_base_flange"]({
            "sketch_name": sk.data, "thickness_mm": 2, "bend_radius_mm": 2,
            "bend_calculation": "bend_deduction", "bend_deduction_mm": 3.5,
        })
        print("base", r["status"])
        print("BEND with part allowance", sketched_bend(adapter, (0, 0), 1, False, True))
        print("   after:", op(adapter, "s", lambda: summary(adapter)))
        print("   folded box:", op(adapter, "b", lambda: raw_box(adapter)))
        print("   params:", (await t["get_sheet_metal_parameters"]()).get("data"))
        await t["close_model"]({"save": False})

    if "jog2" in which:
        # Jog as two sketched bends, both "material inside" (BendPos 1), so
        # each bend's outer face sits on its line. Overall = outer face of the
        # lower leg to outer face of the upper leg; outside offset = overall - t.
        t_mm, r_mm, offset = 2.0, 2.0, 10.0
        overall = offset + t_mm
        for flip2 in (False, True):
            await plate(adapter, t, -50, -20, 50, 20)

            def _jog2(flip2=flip2):
                model = adapter.currentModel
                manager = sm._flag(model.FeatureManager, "InsertSheetMetal3dBend")
                s1 = line_sketch_on_face(adapter, [0, 0, 0], [0, -20, 0], [0, 20, 0])
                select_sketch_and_face(adapter, s1, 0, [-25, 0, 0], 0)
                f1 = manager.InsertSheetMetal3dBend(
                    math.pi / 2, True, 0.002, False, 1, sm._null_callout()
                )
                sm._flag(model, "ForceRebuild3").ForceRebuild3(True)
                box1 = raw_box(adapter)
                # Which way did the free side go, and where is the lower leg's
                # outer face? Plate faces are z = 0 and z = -2 or +2.
                up = box1[5] > 2.5
                d = 1 if up else -1
                z_outer = box1[2] if up else box1[5]
                z1 = z_outer + d * overall
                z_fix = z_outer + d * (r_mm + t_mm + 1.0)
                # The vertical leg's outer face (material inside: at x = 0).
                face_pt = [0, 0, (z_fix + z1) / 2]
                s2 = line_sketch_on_face(adapter, face_pt, [0, -20, z1], [0, 20, z1])
                select_sketch_and_face(adapter, s2, 0, [0, 0, z_fix], 0)
                f2 = manager.InsertSheetMetal3dBend(
                    math.pi / 2, True, 0.002, flip2, 1, sm._null_callout()
                )
                sm._flag(model, "ForceRebuild3").ForceRebuild3(True)
                return {
                    "bend1": f1 and f1.Name, "box1": box1, "up": up,
                    "z_outer": z_outer, "z1": z1,
                    "bend2": f2 and f2.Name, "box2": raw_box(adapter),
                }

            print("JOG2 flip2", flip2, op(adapter, "jog2", _jog2))
            print("   after:", op(adapter, "s", lambda: summary(adapter)))
            await t["set_sheet_metal_flat"]({"flat": True})
            print("   flat box:", op(adapter, "b", lambda: raw_box(adapter)))
            await t["close_model"]({"save": False})

    if "jogvariants" in which:
        for variant in ("short",):
            await plate(adapter, t, -50, -20, 50, 20)

            def _variant(variant=variant):
                model = sm._flag(
                    adapter.currentModel, "InsertSheetMetalJog", "ClearSelection2",
                    "EditSketch", "InsertSketch2",
                )
                ext = sm._flag(model.Extension, "SelectByID2")
                span = {"long_line": 30, "short_line": 12}.get(variant, 20)
                sketch = line_sketch_on_face(
                    adapter, [0, 0, 0], [0, -span, 0], [0, span, 0]
                )
                model.ClearSelection2(True)
                if variant in ("sketch_open", "segment_open"):
                    ext.SelectByID2(sketch.Name, "SKETCH", 0, 0, 0, False, 0,
                                    sm._null_callout(), 0)
                    model.EditSketch()
                    model.ClearSelection2(True)
                    if variant == "segment_open":
                        ext.SelectByID2("", "SKETCHSEGMENT", 0, 0, 0, False, 0,
                                        sm._null_callout(), 0)
                    else:
                        ext.SelectByID2(sketch.Name, "SKETCH", 0, 0, 0, False, 0,
                                        sm._null_callout(), 0)
                else:
                    ext.SelectByID2(sketch.Name, "SKETCH", 0, 0, 0, False, 0,
                                    sm._null_callout(), 0)
                if variant != "sketch_only":
                    ext.SelectByID2("", "FACE", -0.025, 0, 0, True, 0,
                                    sm._null_callout(), 0)
                count = sm._flag(model.SelectionManager, "GetSelectedObjectCount2")
                n = count.GetSelectedObjectCount2(-1)
                before = _feature_count(adapter)
                import pythoncom
                import win32com.client as w32
                i2 = lambda v: w32.VARIANT(pythoncom.VT_I2, v)
                model.InsertSheetMetalJog(math.pi / 2, 0.002, 0.010, False, True,
                                          i2(2), i2(1))
                time.sleep(0.5)
                active = adapter._attempt(lambda: model.GetActiveSketch2())
                if active is not None:
                    model.InsertSketch2(True)
                sm._flag(model, "ForceRebuild3").ForceRebuild3(True)
                return {"selected": n, "built": _feature_count(adapter) > before,
                        "latest": latest_any(adapter)[1]}

            print("JOG", variant, op(adapter, "variant", _variant))
            print("   after:", op(adapter, "s", lambda: summary(adapter)))
            await t["close_model"]({"save": False})

    if "jogmarks" in which:
        await plate(adapter, t, -50, -20, 50, 20)

        def _marks():
            model = sm._flag(adapter.currentModel, "InsertSheetMetalJog", "ClearSelection2")
            sketch = line_sketch_on_face(adapter, [0, 0, 0], [0, -20, 0], [0, 20, 0])
            ext = sm._flag(model.Extension, "SelectByID2")
            seg = sm._flag(
                sm._flag(sketch, "GetSpecificFeature2").GetSpecificFeature2(),
                "GetSketchSegments",
            ).GetSketchSegments()[0]
            tried = []
            for what in ("sketch", "segment"):
                for sm_mark in (0, 1, 2, 4):
                    for f_mark in (0, 1, 2, 4):
                        model.ClearSelection2(True)
                        if what == "sketch":
                            a = ext.SelectByID2(sketch.Name, "SKETCH", 0, 0, 0, False,
                                                sm_mark, sm._null_callout(), 0)
                        else:
                            data = sm._flag(model.SelectionManager,
                                            "CreateSelectData").CreateSelectData()
                            data.Mark = sm_mark
                            a = sm._flag(seg, "Select4").Select4(False, data)
                        b = ext.SelectByID2("", "FACE", -0.025, 0, 0, True, f_mark,
                                            sm._null_callout(), 0)
                        before = _feature_count(adapter)
                        model.InsertSheetMetalJog(math.pi / 2, 0.002, 0.010, False,
                                                  True, 2, 1)
                        time.sleep(0.4)
                        built = _feature_count(adapter) > before
                        tried.append((what, sm_mark, f_mark, a, b, built))
                        if built:
                            return {"built_with": tried[-1]}
            return {"built_with": None, "tried": tried[:4]}

        print("JOG marks:", op(adapter, "marks", _marks))
        print("JOG after:", op(adapter, "s", lambda: summary(adapter)))
        await t["close_model"]({"save": False})

    if "jogsweep" in which:
        await plate(adapter, t, -50, -20, 50, 20)

        def _sweep():
            model = sm._flag(adapter.currentModel, "InsertSheetMetalJog")
            sketch = line_sketch_on_face(adapter, [0, 0, 0], [0, -20, 0], [0, 20, 0])
            for face_first in (False, True):
                for flip in (False, True):
                    for fix in (True, False):
                        for dim_pos in (1, 2, 3):
                            for bend_pos in (1, 2, 3, 4):
                                for radius in (0.002,):
                                    before = _feature_count(adapter)
                                    select_sketch_and_face(
                                        adapter, sketch, 0, [-25, 0, 0], 0, face_first
                                    )
                                    model.InsertSheetMetalJog(
                                        math.pi / 2, radius, 0.010, flip, fix,
                                        dim_pos, bend_pos,
                                    )
                                    time.sleep(0.4)
                                    if _feature_count(adapter) > before:
                                        return {"built_with": (face_first, flip, fix,
                                                               dim_pos, bend_pos)}
            return {"built_with": None}

        print("JOG sweep:", op(adapter, "sweep", _sweep))
        print("JOG after:", op(adapter, "s", lambda: summary(adapter)))
        await t["close_model"]({"save": False})

    if "jog" in which:
        for marks, face_first in (((0, 0), False), ((0, 0), True)):
            await plate(adapter, t, -50, -20, 50, 20)
            print("JOG marks", marks, "face_first", face_first,
                  jog(adapter, marks, 2, 1, face_first))
            after = op(adapter, "s", lambda: summary(adapter))
            print("JOG after:", after)
            await t["close_model"]({"save": False})
            if isinstance(after, dict) and after.get("bends", 0) >= 2:
                break

    if "bend" in which:
        for marks, face_first, allow in (
            ((0, 0), False, False),
            ((0, 0), True, False),
            ((0, 0), False, True),
        ):
            await plate(adapter, t, -50, -20, 50, 20)
            print("BEND face_first", face_first, "allowance", allow,
                  sketched_bend(adapter, marks, 1, face_first, allow))
            after = op(adapter, "s", lambda: summary(adapter))
            print("BEND after:", after)
            await t["close_model"]({"save": False})
            if isinstance(after, dict) and after.get("bends", 0) >= 1:
                break


if __name__ == "__main__":
    asyncio.run(main())
