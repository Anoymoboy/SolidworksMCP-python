"""Probe: legs as later groups of the rails' member feature (auto-trimmed).

    $env:PYTHONPATH = "src"
    .venv/Scripts/python.exe spikes/weldments/probe_leg_trim.py
"""

from __future__ import annotations

import asyncio
import math

from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter
from solidworks_mcp.adapters.solidworks.weldments import (
    _dispatch_array,
    _flag,
    resolve_profile,
)

D = 700 * math.tan(math.radians(10))
R2 = 500 - D


async def build(a, leg_keys, extra_feature_legs=(), align_extra=True, material=True):
    assert (await a.create_part()).is_success
    model = a.currentModel
    assert (await a.create_3d_sketch()).is_success
    sm = _flag(a.currentSketchManager, "Create3PointArc")

    def line(p, q):
        return str(_flag(sm.CreateLine(*(v / 1000 for v in (*p, *q))), "GetName").GetName())

    def arc(p, q, m):
        return str(_flag(sm.Create3PointArc(*(v / 1000 for v in (*p, *q, *m))), "GetName").GetName())

    n = {
        "b_front": line([0, 0, 0], [1700, 0, 0]),
        "b_arc": arc([1700, 0, 0], [1700, 0, -1000], [2200, 0, -500]),
        "b_back": line([1700, 0, -1000], [0, 0, -1000]),
        "b_left": line([0, 0, -1000], [0, 0, 0]),
        "t_front": line([D, 700, -D], [1700, 700, -D]),
        "t_arc": arc([1700, 700, -D], [1700, 700, -1000 + D], [1700 + R2, 700, -500]),
        "t_back": line([1700, 700, -1000 + D], [D, 700, -1000 + D]),
        "t_left": line([D, 700, -1000 + D], [D, 700, -D]),
        "leg_fl": line([0, 0, 0], [D, 700, -D]),
        "leg_bl": line([0, 0, -1000], [D, 700, -1000 + D]),
        "leg_fr": line([1700, 0, 0], [1700, 700, -D]),
        "leg_br": line([1700, 0, -1000], [1700, 700, -1000 + D]),
    }
    assert (await a.exit_sketch()).is_success
    segs = a._wm_segments("3DSketch1")
    _root, standards = a._wm_library("weldment benchmark", "benchmark")
    path, config = resolve_profile(standards, "benchmark", "WLDM-EX1")
    fm = _flag(model.FeatureManager, "InsertWeldmentFeature",
               "CreateStructuralMemberGroup", "InsertStructuralWeldment5")
    fm.InsertWeldmentFeature()

    def group(keys, corner=0, align=False):
        g = fm.CreateStructuralMemberGroup()
        g.Segments = _dispatch_array([segs[n[k]] for k in keys])
        g.ApplyCornerTreatment = corner != 0
        if corner:
            g.CornerTreatmentType = corner
        if align:
            g.AlignmentVector = segs[n["b_front"]]
            g.AlignAxis = 2
        return g

    groups = [group(["b_front", "b_arc", "b_back", "b_left"], 2),
              group(["t_front", "t_arc", "t_back", "t_left"], 2)]
    groups += [group([k], align=True) for k in leg_keys]
    print("FEATURE 1", fm.InsertStructuralWeldment5(path, 1, True, _dispatch_array(groups), config))
    if extra_feature_legs:
        f2 = fm.InsertStructuralWeldment5(
            path, 1, True, _dispatch_array([group([k], align=align_extra) for k in extra_feature_legs]), config)
        print("FEATURE 2", f2)
    if material:
        assert (await a.set_material("1060 Alloy")).is_success
    return model


def legs(model):
    out = []
    for b in _flag(model, "GetBodies2").GetBodies2(0, True) or ():
        b = _flag(b, "GetBodyBox", "GetMassProperties")
        box = [v * 1000 for v in b.GetBodyBox()]
        if box[4] - box[1] > 500:
            out.append(([round(v, 2) for v in box], round(b.GetMassProperties(1.0)[3] * 1e9 * 0.0027, 2), b))
    return out


def face_at_y(body, y):
    for f in _flag(body, "GetFaces").GetFaces() or ():
        box = [v * 1000 for v in _flag(f, "GetBox").GetBox()]
        if abs(box[1] - y) < 0.01 and abs(box[4] - y) < 0.01:
            return f
    return None


def rails(model):
    out = []
    for b in _flag(model, "GetBodies2").GetBodies2(0, True) or ():
        b = _flag(b, "GetBodyBox")
        box = [v * 1000 for v in b.GetBodyBox()]
        if box[4] - box[1] < 100:
            out.append((box, b))
    return out


def vol_g(b):
    return round(_flag(b, "GetMassProperties").GetMassProperties(1.0)[3] * 1e9 * 0.0027, 3)


async def main() -> None:
    a = PyWin32Adapter({})
    await a.connect()

    def run(model):
        tm = _flag(model.FeatureManager, "InsertWeldmentTrimFeature2")

        def trim(cond, to_trim, limits):
            model.ClearSelection2(True)
            f = tm.InsertWeldmentTrimFeature2(cond, 0, 0.0, _dispatch_array(to_trim), _dispatch_array(limits))
            return f and f.Name
        return tm, trim

    def pick(model):
        rail = {}
        for box, b in rails(model):
            low = box[4] < 100
            narrow_x = box[3] - box[0] < 100
            front = box[5] > -200 and box[3] - box[0] > 1000
            back = box[2] < -800 and box[3] - box[0] > 1000 and box[0] < 200
            if low and narrow_x:
                rail["b_left"] = b
            elif low and front:
                rail["b_front"] = b
            elif not low and narrow_x:
                rail["t_left"] = b
            elif not low and front:
                rail["t_front"] = b
            elif low and back:
                rail["b_back"] = b
            elif not low and back:
                rail["t_back"] = b
        lg = {}
        for box, _g, b in legs(model):
            key = ("l" if box[0] < 1000 else "r") + ("f" if box[5] > 0 else "b")
            lg[key] = b
        return rail, lg

    def leg(model, key):
        for box, _g, b in legs(model):
            cx, cz = (box[0] + box[3]) / 2, (box[2] + box[5]) / 2
            k = ("l" if cx < 1000 else "r") + ("f" if cz > -500 else "b")
            if k == key:
                return b
        return None

    def rail_face(model, rail_key, y):
        return face_at_y(pick(model)[0][rail_key], y)

    bottom = {"lf": "b_left", "lb": "b_left", "rf": "b_front", "rb": "b_back"}
    top = {"lf": "t_left", "lb": "t_left", "rf": "t_front", "rb": "t_back"}
    for cond in (2, 3, 0):
        model = await build(a, [], ["leg_fl", "leg_bl", "leg_fr", "leg_br"])
        _tm, trim = run(model)
        for key in ("lf", "rf"):
            f1 = trim(cond, [leg(model, key)], [rail_face(model, bottom[key], 45.0)])
            g1 = vol_g(leg(model, key))
            f2 = trim(cond, [leg(model, key)], [rail_face(model, top[key], 655.0)])
            print("cond", cond, key, f1, g1, f2, vol_g(leg(model, key)), "(lf 4376.91, rf 4312.37)")


if __name__ == "__main__":
    asyncio.run(main())
