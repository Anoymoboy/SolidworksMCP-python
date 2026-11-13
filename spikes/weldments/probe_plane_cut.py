"""Probe: cut chosen member bodies with a plane (Cut With Surface, scoped).

Clean leg trims (planes y = 45, y = 655) and a three-member miter (the
leg cut by the bisector planes with both top rails), one body's mass,
and End Butt1 vs End Butt2 on the rail chains.

    $env:PYTHONPATH = "src"
    .venv/Scripts/python.exe spikes/weldments/probe_plane_cut.py
"""

from __future__ import annotations

import asyncio
import sys

import numpy as np
import pythoncom
import win32com.client

sys.path.insert(0, "spikes/weldments")
from probe_leg_trim import D, build, legs, rails  # noqa: E402

from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter  # noqa: E402
from solidworks_mcp.adapters.solidworks.weldments import _dispatch_array, _flag  # noqa: E402

NULL = win32com.client.VARIANT(pythoncom.VT_DISPATCH, None)


def plane_through(a, model, point, normal):
    """A reference plane through ``point`` (mm) perpendicular to ``normal``."""
    from solidworks_mcp.adapters.solidworks.features import _BodyEntityPicker

    n = np.asarray(normal, float)
    n /= np.linalg.norm(n)
    p = np.asarray(point, float)
    model.ClearSelection2(True)
    model.Insert3DSketch2(True)
    sm = _flag(model.SketchManager, "CreateLine")
    sm.AddToDB = True
    ln = sm.CreateLine(*(c / 1000 for c in (*p, *(p + 100 * n))))
    sm.AddToDB = False
    model.Insert3DSketch2(True)
    model.ClearSelection2(True)
    picker = _BodyEntityPicker(a)
    picker.select(ln, False, 0)
    picker.select(_flag(ln, "GetStartPoint2").GetStartPoint2(), True, 1)
    fm = _flag(model.FeatureManager, "InsertRefPlane")
    made = fm.InsertRefPlane(2, 0, 4, 0, 0, 0)
    print("InsertRefPlane ->", made)
    return a._sm_latest("RefPlane")


def leg_body(model, key):
    for box, _g, b in legs(model):
        cx, cz = (box[0] + box[3]) / 2, (box[2] + box[5]) / 2
        if ("l" if cx < 1000 else "r") + ("f" if cz > -500 else "b") == key:
            return b
    return None


def grams(body):
    return round(_flag(body, "GetMassProperties").GetMassProperties(1.0)[3] * 1e9 * 0.0027, 3)


def cut(model, plane, bodies, flip):
    model.ClearSelection2(True)
    _flag(plane, "Select2").Select2(False, 0)
    fm = _flag(model.FeatureManager, "InsertCutSurface")
    err = win32com.client.VARIANT(pythoncom.VT_BYREF | pythoncom.VT_I4, 0)
    f = fm.InsertCutSurface(flip, 0, True, False, _dispatch_array(bodies), err)
    return f and f.Name, err.value


def body_mass_selected(a, model, body):
    from solidworks_mcp.adapters.solidworks.features import _BodyEntityPicker

    model.ClearSelection2(True)
    _BodyEntityPicker(a).select(body, False, 0)
    mp = _flag(model.Extension, "CreateMassProperty2").CreateMassProperty2()
    m1 = mp.Mass * 1000
    mp2 = _flag(model.Extension, "CreateMassProperty2").CreateMassProperty2()
    mp2.SelectedItems = _dispatch_array([body])
    _flag(mp2, "Recalculate").Recalculate()
    m2 = mp2.Mass * 1000
    model.ClearSelection2(True)
    return round(m1, 3), round(m2, 3)


def end_face(body, point, axis):
    """The planar face of ``body`` nearest ``point`` whose normal runs along ``axis``."""
    axis = np.asarray(axis, float) / np.linalg.norm(axis)
    best = None
    for f in _flag(body, "GetFaces").GetFaces() or ():
        f = _flag(f, "GetSurface", "GetBox", "Normal")
        surf = _flag(f.GetSurface(), "IsPlane")
        if not surf.IsPlane():
            continue
        normal = np.asarray(f.Normal() if callable(f.Normal) else f.Normal, float)
        if abs(abs(normal.dot(axis)) - 1) > 1e-6:
            continue
        box = np.asarray(f.GetBox(), float) * 1000
        centre = (box[:3] + box[3:]) / 2
        d = np.linalg.norm(centre - point)
        if best is None or d < best[0]:
            best = (d, f)
    return best and best[1]


def move_face(a, model, face, distance_mm):
    from solidworks_mcp.adapters.solidworks.features import _BodyEntityPicker

    model.ClearSelection2(True)
    _BodyEntityPicker(a).select(face, False, 1)
    fm = _flag(model.FeatureManager, "InsertMoveFace3")
    f = fm.InsertMoveFace3(0, False, 0.0, distance_mm / 1000, None, None, 0, distance_mm / 1000)
    return f and f.Name


def rail_body(model, key):
    for box, b in rails(model):
        low = box[4] < 100
        narrow_x = box[3] - box[0] < 100
        front = box[5] > -200 and box[3] - box[0] > 1000
        if not low and key == "t_left" and narrow_x:
            return b
        if not low and key == "t_front" and front:
            return b
    return None


def tmiter(model, to_trim, boundary):
    model.ClearSelection2(True)
    fm = _flag(model.FeatureManager, "InsertWeldmentTrimFeature2")
    f = fm.InsertWeldmentTrimFeature2(1, 0, 0.0, _dispatch_array([to_trim]), _dispatch_array([boundary]))
    return f and f.Name


def box_of(b):
    return [round(v * 1000, 2) for v in _flag(b, "GetBodyBox").GetBodyBox()]


async def main() -> None:
    a = PyWin32Adapter({})
    await a.connect()
    corner = np.array([D, 700, -D])
    t = corner / np.linalg.norm(corner)
    model = await build(a, [], ["leg_fl", "leg_bl", "leg_fr", "leg_br"])
    model = _flag(model, "Insert3DSketch2", "ClearSelection2")
    floor = plane_through(a, model, [0, 45, 0], [0, 1, 0])
    cut(model, floor, [b for _x, _g, b in legs(model)], False)
    roof = plane_through(a, model, [0, 655, 0], [0, -1, 0])
    cut(model, roof, [leg_body(model, k) for k in ("lb", "rf", "rb")], False)
    print("extend", move_face(a, model, end_face(leg_body(model, "lf"), corner, t), 100.0),
          grams(leg_body(model, "lf")))
    for label, u_rail in (("t_front", [1, 0, 0]), ("t_left", [0, 0, -1])):
        plane = plane_through(a, model, corner, -t - np.asarray(u_rail, float))
        print("bisector", label, cut(model, plane, [leg_body(model, "lf")], False),
              grams(leg_body(model, "lf")))
    print("Q5 lf", grams(leg_body(model, "lf")), "(4602.12)")


if __name__ == "__main__":
    asyncio.run(main())
