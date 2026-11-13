"""Probe: weldment Trim/Extend, end cap and gusset (phase 2).

The L: Line1 (0,0,0)-(400,0,0) and Line2 (0,0,0)-(0,300,0), ANSI inch square
tube 2 x 2 x 0.25 (50.8 mm), one group with no corner treatment, so the two
members overlap at the origin.

- trim: ``InsertWeldmentTrimFeature2(end_cond, options, gap, bodies_to_trim,
  boundary)`` for end_cond 0..3 and options 0/1, the x member trimmed
  against the y member; each body's box after.
- cap: a single 300 mm member along x, its end face at x = 300 selected,
  ``InsertEndCapFeature3`` with a few argument sets; volume change and the
  ``IEndCapFeatureData`` read back.
- gusset: the L mitred, the two inner side faces at the corner selected,
  ``InsertGussetFeature3``; volume change and ``IGussetFeatureData``.

    $env:PYTHONPATH = "src;spikes\\weldments"
    .venv\\Scripts\\python.exe spikes\\weldments\\probe_trim_cap_gusset.py [trim|cap|gusset]
"""

from __future__ import annotations

import asyncio
import sys
import time

from spike_weldment import CONFIG, PROFILE, dispatch_array, op

from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter
from solidworks_mcp.adapters.solidworks import sheet_metal as sm
from solidworks_mcp.adapters.solidworks.features import (
    _BodyEntityPicker,
    _feature_count,
)


def bodies(adapter):
    return list(sm._flag(adapter.currentModel, "GetBodies2").GetBodies2(0, True) or ())


def box(body):
    b = sm._flag(body, "GetBodyBox").GetBodyBox()
    return [round(v * 1000, 2) for v in b]


def summary(adapter):
    return {
        "bodies": [box(b) for b in bodies(adapter)],
        "volume": adapter._sm_volume(),
        "types": [adapter._sm_type(f) for f in adapter._sm_features()][-4:],
    }


def build(adapter, lines, corner):
    model = sm._flag(adapter.currentModel, "Insert3DSketch2", "ClearSelection2")
    sk = sm._flag(adapter.currentModel.SketchManager, "CreateLine")
    model.ClearSelection2(True)
    model.Insert3DSketch2(True)
    sk.AddToDB = True
    segs = [sk.CreateLine(*[v / 1000 for v in a + b]) for a, b in lines]
    sk.AddToDB = False
    model.Insert3DSketch2(True)
    fm = sm._flag(model.FeatureManager, "InsertWeldmentFeature",
                  "CreateStructuralMemberGroup", "InsertStructuralWeldment5")
    fm.InsertWeldmentFeature()
    g = fm.CreateStructuralMemberGroup()
    g.Segments = dispatch_array(segs)
    g.ApplyCornerTreatment = corner is not None
    if corner:
        g.CornerTreatmentType = corner
    feat = fm.InsertStructuralWeldment5(PROFILE, 1, True, dispatch_array([g]), CONFIG)
    return feat.Name


def body_at(adapter, point_mm):
    """The body whose face is nearest the point."""
    face, d = _BodyEntityPicker(adapter).nearest("GetFaces", tuple(v / 1000 for v in point_mm))
    return sm._flag(face, "GetBody").GetBody(), round(d * 1000, 3)


def face_at(adapter, point_mm):
    return _BodyEntityPicker(adapter).nearest("GetFaces", tuple(v / 1000 for v in point_mm))


L = [([0, 0, 0], [400, 0, 0]), ([0, 0, 0], [0, 300, 0])]


async def probe_trim(adapter):
    for end_cond in (0, 1, 2, 3):
        for options in (0, 1, 2):
            assert (await adapter.create_part()).is_success
            op(adapter, "b", lambda: build(adapter, L, None))

            def _trim(end_cond=end_cond, options=options):
                x_body, _ = body_at(adapter, [200, 25.4, 0])
                y_body, _ = body_at(adapter, [25.4, 150, 0])
                fm = sm._flag(adapter.currentModel.FeatureManager, "InsertWeldmentTrimFeature2")
                sm._flag(adapter.currentModel, "ClearSelection2").ClearSelection2(True)
                before = _feature_count(adapter)
                f = fm.InsertWeldmentTrimFeature2(
                    end_cond, options, 0.0,
                    dispatch_array([x_body]), dispatch_array([y_body]),
                )
                return {"feat": None if f is None else f.Name,
                        "added": (_feature_count(adapter) or 0) - (before or 0)}

            r = op(adapter, "trim", _trim)
            time.sleep(0.3)
            print("TRIM end", end_cond, "opt", options, r, op(adapter, "s", lambda: summary(adapter))["bodies"])
            await adapter.close_model(False)


async def probe_trim_corner(adapter):
    """Corner types with both bodies in 'to trim' and nothing / each other as boundary."""
    for end_cond in (1, 2, 3):
        for layout in ("both_trim_no_boundary", "both_trim_both_boundary"):
            assert (await adapter.create_part()).is_success
            op(adapter, "b", lambda: build(adapter, L, None))

            def _trim(end_cond=end_cond, layout=layout):
                x_body, _ = body_at(adapter, [200, 25.4, 0])
                y_body, _ = body_at(adapter, [25.4, 150, 0])
                fm = sm._flag(adapter.currentModel.FeatureManager, "InsertWeldmentTrimFeature2")
                trim = dispatch_array([x_body, y_body])
                bound = dispatch_array([]) if layout.endswith("no_boundary") else dispatch_array([x_body, y_body])
                f = fm.InsertWeldmentTrimFeature2(end_cond, 0, 0.0, trim, bound)
                return None if f is None else f.Name

            r = op(adapter, "trim", _trim)
            time.sleep(0.3)
            print("CORNER end", end_cond, layout, r, op(adapter, "s", lambda: summary(adapter))["bodies"])
            await adapter.close_model(False)


async def probe_cap(adapter):
    arg_sets = [
        # depth, given_offset, chamfer, offset, ratio, chamfer_v, corner, depth_offset, reverse, inward
        (0.005, True, False, 0.003, 0.5, 0.0, False, 0.0, False, 0),
        (0.005, True, False, 0.003, 0.5, 0.0, False, 0.0, False, 1),
        (0.005, False, False, 0.0, 0.5, 0.0, False, 0.0, False, 0),
        (0.005, True, True, 0.003, 0.5, 0.002, True, 0.0, False, 0),
    ]
    for args in arg_sets:
        assert (await adapter.create_part()).is_success
        op(adapter, "b", lambda: build(adapter, [([0, 0, 0], [300, 0, 0])], None))
        before = op(adapter, "s", lambda: summary(adapter))

        def _cap(args=args):
            face, d = face_at(adapter, [300, 0, 20])
            model = sm._flag(adapter.currentModel, "ClearSelection2")
            model.ClearSelection2(True)
            ok = _BodyEntityPicker(adapter).select(face, False, 0)
            fm = sm._flag(adapter.currentModel.FeatureManager, "InsertEndCapFeature3")
            f = fm.InsertEndCapFeature3(*args)
            info = {"face_d": round(d * 1000, 3), "selected": ok, "feat": None if f is None else f.Name}
            if f is not None:
                data = sm._flag(sm._flag(f, "GetDefinition").GetDefinition())
                for name in ("Thickness", "DepthDistance", "OffsetDistance", "IsEndCapInward",
                             "UseThicknessRatioForOffset", "ThicknessRatioForOffset",
                             "UseChamferCorners", "ChamferDistance", "UseReverse"):
                    info[name] = adapter._attempt(lambda n=name: getattr(data, n))
            return info

        r = op(adapter, "cap", _cap)
        time.sleep(0.3)
        after = op(adapter, "s", lambda: summary(adapter))
        print("CAP", args, r, "dvol", round((after["volume"] or 0) - (before["volume"] or 0), 1),
              "nbodies", len(after["bodies"]), after["bodies"][-1:])
        await adapter.close_model(False)


async def probe_gusset(adapter):
    arg_sets = [
        # depth(thk), dir, loc, is_profile(polygon?), d1, d2, d3, angle, d4, offset?, offset_d,
        # crv, rev_dir, rev_face, use_len, d5, d6, chamfer_angle, use_len_chamfer, chamfer
        (0.005, 1, 1, False, 0.05, 0.05, 0.0, 0.7853981, 0.0, False, 0.0, 0, False, False, False, 0.0, 0.0, 0.0, False, False),
        (0.005, 1, 1, True, 0.05, 0.05, 0.02, 0.7853981, 0.0, False, 0.0, 0, False, False, False, 0.0, 0.0, 0.0, False, False),
        (0.005, 0, 0, False, 0.05, 0.05, 0.0, 0.7853981, 0.0, False, 0.0, 0, False, False, False, 0.0, 0.0, 0.0, False, False),
    ]
    for args in arg_sets:
        assert (await adapter.create_part()).is_success
        op(adapter, "b", lambda: build(adapter, L, 1))
        before = op(adapter, "s", lambda: summary(adapter))

        def _gusset(args=args):
            # Inner side faces near the corner: x member's +y face, y member's +x face.
            f1, d1 = face_at(adapter, [100, 25.4, 0])
            f2, d2 = face_at(adapter, [25.4, 100, 0])
            model = sm._flag(adapter.currentModel, "ClearSelection2")
            model.ClearSelection2(True)
            picker = _BodyEntityPicker(adapter)
            s1 = picker.select(f1, False, 0)
            s2 = picker.select(f2, True, 0)
            fm = sm._flag(adapter.currentModel.FeatureManager, "InsertGussetFeature3")
            f = fm.InsertGussetFeature3(*args)
            info = {"d": (round(d1 * 1000, 3), round(d2 * 1000, 3)), "sel": (s1, s2),
                    "feat": None if f is None else f.Name}
            if f is not None:
                data = sm._flag(f, "GetDefinition").GetDefinition()
                for name in ("Thickness", "ThicknessType", "ProfileType", "ProfileLocation",
                             "ProfileDistance1", "ProfileDistance2", "ProfileDistance3",
                             "ProfileAngle", "UseAngle"):
                    info[name] = adapter._attempt(lambda n=name: getattr(data, n))
            return info

        r = op(adapter, "gusset", _gusset)
        time.sleep(0.3)
        after = op(adapter, "s", lambda: summary(adapter))
        print("GUSSET", args[:5], r, "dvol", round((after["volume"] or 0) - (before["volume"] or 0), 1),
              "nbodies", len(after["bodies"]))
        await adapter.close_model(False)


async def main() -> None:
    which = set(sys.argv[1:]) or {"trim", "corner", "cap", "gusset"}
    adapter = PyWin32Adapter({})
    await adapter.connect()
    if "trim" in which:
        await probe_trim(adapter)
    if "corner" in which:
        await probe_trim_corner(adapter)
    if "cap" in which:
        await probe_cap(adapter)
    if "gusset" in which:
        await probe_gusset(adapter)


if __name__ == "__main__" and sys.argv[1:] not in (["endtrim"], ["gsweep"], ["gmap"]):
    asyncio.run(main())


def build_groups(adapter, groups_lines):
    """One member feature, one group per list of lines."""
    model = sm._flag(adapter.currentModel, "Insert3DSketch2", "ClearSelection2")
    sk = sm._flag(adapter.currentModel.SketchManager, "CreateLine")
    model.ClearSelection2(True)
    model.Insert3DSketch2(True)
    sk.AddToDB = True
    segs = [[sk.CreateLine(*[v / 1000 for v in a + b]) for a, b in lines] for lines in groups_lines]
    sk.AddToDB = False
    model.Insert3DSketch2(True)
    fm = sm._flag(model.FeatureManager, "InsertWeldmentFeature",
                  "CreateStructuralMemberGroup", "InsertStructuralWeldment5")
    fm.InsertWeldmentFeature()
    groups = []
    for s in segs:
        g = fm.CreateStructuralMemberGroup()
        g.Segments = dispatch_array(s)
        g.ApplyCornerTreatment = False
        groups.append(g)
    return fm.InsertStructuralWeldment5(PROFILE, 1, True, dispatch_array(groups), CONFIG).Name


async def probe_end_trim(adapter):
    # Y bar at x = 0 (y 0..300) first, then an X bar starting at x = start.
    cases = [
        ("overshoot body", -100, "body", 0),
        ("overshoot face", -100, "face", 0),
        ("short body", 100, "body", 0),
        ("short body opt1", 100, "body", 1),
        ("short body opt2", 100, "body", 2),
        ("short body opt4", 100, "body", 4),
        ("short face opt1", 100, "face", 1),
        ("short face opt4", 100, "face", 4),
    ]
    for label, start, boundary, options in cases:
        assert (await adapter.create_part()).is_success
        op(adapter, "b", lambda start=start: build_groups(
            adapter, [[([0, 0, 0], [0, 300, 0])], [([start, 150, 0], [400, 150, 0])]]))

        def _trim(boundary=boundary, options=options):
            x_body, _ = body_at(adapter, [300, 175.4, 0])
            if boundary == "body":
                bound, _ = body_at(adapter, [0, 50, 25.4])
            else:
                bound, _ = face_at(adapter, [25.4, 50, 0])
            fm = sm._flag(adapter.currentModel.FeatureManager, "InsertWeldmentTrimFeature2")
            f = fm.InsertWeldmentTrimFeature2(0, options, 0.0, dispatch_array([x_body]),
                                              dispatch_array([bound]))
            return None if f is None else f.Name

        r = op(adapter, "trim", _trim)
        time.sleep(0.3)
        print("ENDTRIM", label, r, op(adapter, "s", lambda: summary(adapter))["bodies"])
        await adapter.close_model(False)


async def probe_gusset_sweep(adapter):
    """First call that builds a gusset in the mitred L's inner corner."""
    assert (await adapter.create_part()).is_success
    op(adapter, "b", lambda: build(adapter, L, 1))
    before = op(adapter, "s", lambda: summary(adapter))["volume"]

    def _sweep():
        tried = 0
        fm = sm._flag(adapter.currentModel.FeatureManager,
                      "InsertGussetFeature2", "InsertGussetFeature3")
        model = sm._flag(adapter.currentModel, "ClearSelection2")
        picker = _BodyEntityPicker(adapter)
        for crv in (0, -1, 1):
            for loc in (0, 1, 2):
                for dirt in (0, 1, 2):
                    for how in ("f2", "f3m0", "f3m1"):
                        f1, _ = face_at(adapter, [100, 25.4, 0])
                        f2, _ = face_at(adapter, [25.4, 100, 0])
                        model.ClearSelection2(True)
                        common = (0.005, dirt, loc, False, 0.05, 0.05, 0.0, 0.7853981, 0.0,
                                  False, 0.0, crv, False, False, False)
                        if how == "f2":
                            f = fm.InsertGussetFeature2(*common, dispatch_array([f1, f2]))
                        else:
                            mark = 0 if how == "f3m0" else 1
                            picker.select(f1, False, mark)
                            picker.select(f2, True, mark)
                            f = fm.InsertGussetFeature3(*common, 0.0, 0.0, 0.0, False, False)
                        tried += 1
                        if f is not None:
                            return {"built": f.Name, "crv": crv, "loc": loc, "dir": dirt,
                                    "how": how, "tried": tried}
        return {"built": None, "tried": tried}

    r = op(adapter, "sweep", _sweep)
    time.sleep(0.3)
    after = op(adapter, "s", lambda: summary(adapter))
    print("GSWEEP", r, "dvol", round((after["volume"] or 0) - (before or 0), 1),
          "nbodies", len(after["bodies"]), after["bodies"])


async def probe_gusset_map(adapter):
    """Where loc/dir put the gusset (z extents), and the polygon profile volume."""
    assert (await adapter.create_part()).is_success
    op(adapter, "b", lambda: build(adapter, L, 1))

    def _one(loc, dirt, polygon, d3):
        model = sm._flag(adapter.currentModel, "EditUndo2")
        fm = sm._flag(adapter.currentModel.FeatureManager, "InsertGussetFeature2")
        f1, _ = face_at(adapter, [100, 25.4, 0])
        f2, _ = face_at(adapter, [25.4, 100, 0])
        before = adapter._sm_volume()
        f = fm.InsertGussetFeature2(0.005, dirt, loc, polygon, 0.05, 0.05, d3, 0.7853981, 0.0,
                                    False, 0.0, 0, False, False, False, dispatch_array([f1, f2]))
        if f is None:
            return None
        gusset = [b for b in bodies(adapter) if box(b)[2] > -25 or box(b)[5] < 25]
        out = {"dvol": round(adapter._sm_volume() - before, 1),
               "z": [(box(b)[2], box(b)[5]) for b in gusset if box(b)[5] - box(b)[2] < 20]}
        model.EditUndo2(1)
        return out

    for loc in (0, 1, 2):
        for dirt in (0, 1, 2):
            print("GMAP loc", loc, "dir", dirt, op(adapter, "g", lambda: _one(loc, dirt, False, 0.0)))
    print("GMAP polygon d3=20", op(adapter, "g", lambda: _one(1, 1, True, 0.02)))
    await adapter.close_model(False)


async def probe_extend(adapter):
    for options in (8, 16, 32, 64, 3, 7):
        assert (await adapter.create_part()).is_success
        op(adapter, "b", lambda: build_groups(
            adapter, [[([0, 0, 0], [0, 300, 0])], [([100, 150, 0], [400, 150, 0])]]))

        def _trim(options=options):
            x_body, _ = body_at(adapter, [300, 175.4, 0])
            bound, _ = body_at(adapter, [0, 50, 25.4])
            fm = sm._flag(adapter.currentModel.FeatureManager, "InsertWeldmentTrimFeature2")
            f = fm.InsertWeldmentTrimFeature2(0, options, 0.0, dispatch_array([x_body]),
                                              dispatch_array([bound]))
            return None if f is None else f.Name

        r = op(adapter, "trim", _trim)
        time.sleep(0.3)
        print("EXTEND opt", options, r, op(adapter, "s", lambda: summary(adapter))["bodies"])
        await adapter.close_model(False)


async def endtrim_main() -> None:
    adapter = PyWin32Adapter({})
    await adapter.connect()
    if sys.argv[1:] == ["gsweep"]:
        await probe_gusset_sweep(adapter)
    elif sys.argv[1:] == ["gmap"]:
        await probe_gusset_map(adapter)
        await probe_extend(adapter)
    else:
        await probe_end_trim(adapter)


if __name__ == "__main__" and sys.argv[1:] in (["endtrim"], ["gsweep"], ["gmap"]):
    asyncio.run(endtrim_main())
