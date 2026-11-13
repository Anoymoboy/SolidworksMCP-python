"""Probe: the weldment sample benchmark frame (Q2-Q5) built live.

Findings (SOLIDWORKS 2025, 2026-11-13):
- 3D arcs: ``ISketchManager.Create3PointArc(start, end, mid)`` in a 3D sketch
  lands exactly (R500 semicircle 1570.80 mm).
- End Butt1 (``CornerTreatmentType`` 2) on a chain with an arc gives butted
  corners (body boxes) and the Q3 mass 77001.15 g.
- Profile alignment: ``AlignmentVector`` = a sketch segment, ``AlignAxis``
  1 = the profile's horizontal axis, 2 = its vertical axis.
- Legs trimmed against rail *bodies* (end trim) do not change; trimmed
  against a rail *face* they stop at its plane.

    $env:PYTHONPATH = "src"
    .venv\\Scripts\\python.exe spikes\\weldments\\probe_benchmark_frame.py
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
LEGS = ("leg_fl", "leg_bl", "leg_fr", "leg_br")


async def build(a: PyWin32Adapter) -> dict:
    assert (await a.create_part()).is_success
    model = a.currentModel
    assert (await a.create_3d_sketch()).is_success
    sm = _flag(a.currentSketchManager, "Create3PointArc")

    def line(p, q):
        return str(_flag(sm.CreateLine(*(v / 1000 for v in (*p, *q))), "GetName").GetName())

    def arc(p, q, m):
        return str(
            _flag(sm.Create3PointArc(*(v / 1000 for v in (*p, *q, *m))), "GetName").GetName()
        )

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
    fm = _flag(
        model.FeatureManager,
        "InsertWeldmentFeature",
        "CreateStructuralMemberGroup",
        "InsertStructuralWeldment5",
    )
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

    fm.InsertStructuralWeldment5(
        path, 1, True,
        _dispatch_array([
            group(["b_front", "b_arc", "b_back", "b_left"], 2),
            group(["t_front", "t_arc", "t_back", "t_left"], 2),
        ]),
        config,
    )
    fm.InsertStructuralWeldment5(
        path, 1, True, _dispatch_array([group([k], align=True) for k in LEGS]), config
    )
    assert (await a.set_material("1060 Alloy")).is_success
    return {"model": model}


def bodies(model):
    out = []
    for b in _flag(model, "GetBodies2").GetBodies2(0, True) or ():
        b = _flag(b, "GetBodyBox", "GetMassProperties", "GetFaces")
        box = [v * 1000 for v in b.GetBodyBox()]
        out.append((box, b.GetMassProperties(1.0)[3] * 1e9, b))
    return out


def is_leg(bx):
    return bx[4] - bx[1] > 500


def is_fl(bx):
    return is_leg(bx) and bx[0] < 0 and bx[5] > 0


def is_bottom(bx):
    return bx[4] < 100


def is_top(bx):
    return bx[1] > 600 and bx[4] - bx[1] < 100


def is_t_left(bx):
    return is_top(bx) and bx[3] - bx[0] < 100


def is_t_front(bx):
    return is_top(bx) and bx[3] - bx[0] > 1000 and bx[5] > -200


def pick(model, pred):
    return [b for box, _v, b in bodies(model) if pred(box)]


def planar_face(body, y):
    for f in body.GetFaces() or ():
        box = [v * 1000 for v in _flag(f, "GetBox").GetBox()]
        if abs(box[1] - y) < 0.01 and abs(box[4] - y) < 0.01:
            return f
    return None


def trim(model, cond, to_trim, limits):
    fm = _flag(model.FeatureManager, "InsertWeldmentTrimFeature2")
    model.ClearSelection2(True)
    f = fm.InsertWeldmentTrimFeature2(cond, 0, 0.0, _dispatch_array(to_trim), _dispatch_array(limits))
    return f and f.Name


def body_mass(model, chosen):
    mp = _flag(model.Extension, "CreateMassProperty2").CreateMassProperty2()
    mp.SelectedItems = _dispatch_array(chosen)
    return mp.Mass * 1000


async def main() -> None:
    a = PyWin32Adapter({})
    await a.connect()

    # Q4: legs end-trimmed to the bottom rails' top face and the top rails'
    # bottom face.
    ctx = await build(a)
    model = ctx["model"]
    floor = planar_face(pick(model, lambda b: is_bottom(b) and b[3] - b[0] < 100)[0], 45.0)
    print("Q4 trim bottom", trim(model, 0, pick(model, is_leg), [floor]))
    roof = planar_face(pick(model, is_t_left)[0], 655.0)
    print("Q4 trim top", trim(model, 0, pick(model, is_leg), [roof]))
    for box, vol, _b in bodies(model):
        if is_leg(box):
            print("  leg", [round(v, 2) for v in box], round(vol, 1))
    print("Q4 MASS g", (await a.get_mass_properties()).data.mass * 1000, "(94379.61)")
    print("Q4 fl body mass g", body_mass(model, pick(model, is_fl)), "(4376.91)")

    # Q5: the front-left leg mitred to both top rails instead.
    ctx = await build(a)
    model = ctx["model"]
    floor = planar_face(pick(model, lambda b: is_bottom(b) and b[3] - b[0] < 100)[0], 45.0)
    print("Q5 trim bottom", trim(model, 0, pick(model, is_leg), [floor]))
    roof = planar_face(pick(model, is_t_left)[0], 655.0)
    others = [b for box, _v, b in bodies(model) if is_leg(box) and not is_fl(box)]
    print("Q5 trim top (3)", trim(model, 0, others, [roof]))
    print("Q5 miter fl/t_front", trim(model, 1, pick(model, is_fl), pick(model, is_t_front)))
    print("  fl", [round(v * 0.0027, 2) for box, v, _b in bodies(model) if is_fl(box)])
    print("Q5 miter fl/t_left", trim(model, 1, pick(model, is_fl), pick(model, is_t_left)))
    print("  fl", [round(v * 0.0027, 2) for box, v, _b in bodies(model) if is_fl(box)])
    print("Q5 fl body mass g", body_mass(model, pick(model, is_fl)), "(4602.12)")


if __name__ == "__main__":
    asyncio.run(main())
