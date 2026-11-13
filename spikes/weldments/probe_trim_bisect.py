"""Probe: which difference stops Trim/Extend on the benchmark frame's legs.

    $env:PYTHONPATH = "src"
    .venv/Scripts/python.exe spikes/weldments/probe_trim_bisect.py
"""

from __future__ import annotations

import asyncio

from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter
from solidworks_mcp.adapters.solidworks.weldments import (
    _dispatch_array,
    _flag,
    resolve_profile,
)


async def case(a, profile, separate, post_end):
    """A post along y and a bar along x crossing it; trim the bar against the post."""
    assert (await a.create_part()).is_success
    model = a.currentModel
    assert (await a.create_3d_sketch()).is_success
    sm = a.currentSketchManager
    post = sm.CreateLine(0, 0, 0, 0, 0.3, 0)
    bar = sm.CreateLine(post_end / 1000, 0.15, 0, 0.4, 0.15, 0)
    names = [str(_flag(s, "GetName").GetName()) for s in (post, bar)]
    assert (await a.exit_sketch()).is_success
    segs = a._wm_segments("3DSketch1")
    _root, standards = a._wm_library(*profile[:2])
    path, config = resolve_profile(standards, profile[1], profile[2])
    fm = _flag(model.FeatureManager, "InsertWeldmentFeature",
               "CreateStructuralMemberGroup", "InsertStructuralWeldment5",
               "InsertWeldmentTrimFeature2")
    fm.InsertWeldmentFeature()

    def group(name):
        g = fm.CreateStructuralMemberGroup()
        g.Segments = _dispatch_array([segs[name]])
        g.ApplyCornerTreatment = False
        return g

    if separate:
        fm.InsertStructuralWeldment5(path, 1, True, _dispatch_array([group(names[0])]), config)
        fm.InsertStructuralWeldment5(path, 1, True, _dispatch_array([group(names[1])]), config)
    else:
        fm.InsertStructuralWeldment5(path, 1, True, _dispatch_array([group(names[0]), group(names[1])]), config)

    def bodies():
        out = []
        for b in _flag(model, "GetBodies2").GetBodies2(0, True) or ():
            b = _flag(b, "GetBodyBox")
            out.append(([round(v * 1000, 2) for v in b.GetBodyBox()], b))
        return out

    before = bodies()
    post_b = [b for box, b in before if box[4] - box[1] > 250][0]
    bar_b = [b for box, b in before if box[3] - box[0] > 200][0]
    model.ClearSelection2(True)
    f = fm.InsertWeldmentTrimFeature2(0, 0, 0.0, _dispatch_array([bar_b]), _dispatch_array([post_b]))
    after = bodies()
    print(profile[2], "separate" if separate else "one feature", "bar starts at", post_end,
          "->", f and f.Name, "bodies", len(before), "->", len(after),
          "x-extents", sorted(round(box[3] - box[0], 2) for box, _b in after))


async def corner(a, separate, cond, x_first, y_end=(0, 0.3, 0), profile=("ansi inch", "square tube", "2 x 2 x 0.25")):
    """An L: x member (0..400) and y member (0..300) meeting at the origin."""
    assert (await a.create_part()).is_success
    model = a.currentModel
    assert (await a.create_3d_sketch()).is_success
    sm = a.currentSketchManager
    xs = sm.CreateLine(0, 0, 0, 0.4, 0, 0)
    ys = sm.CreateLine(0, 0, 0, *y_end)
    names = [str(_flag(s, "GetName").GetName()) for s in (xs, ys)]
    assert (await a.exit_sketch()).is_success
    segs = a._wm_segments("3DSketch1")
    _root, standards = a._wm_library(profile[0], profile[1])
    path, config = resolve_profile(standards, profile[1], profile[2])
    fm = _flag(model.FeatureManager, "InsertWeldmentFeature",
               "CreateStructuralMemberGroup", "InsertStructuralWeldment5",
               "InsertWeldmentTrimFeature2")
    fm.InsertWeldmentFeature()

    def group(name):
        g = fm.CreateStructuralMemberGroup()
        g.Segments = _dispatch_array([segs[name]])
        g.ApplyCornerTreatment = False
        return g

    order = names if x_first else names[::-1]
    if separate:
        for nm in order:
            fm.InsertStructuralWeldment5(path, 1, True, _dispatch_array([group(nm)]), config)
    else:
        g = fm.CreateStructuralMemberGroup()
        g.Segments = _dispatch_array([segs[n] for n in names])
        g.ApplyCornerTreatment = False
        fm.InsertStructuralWeldment5(path, 1, True, _dispatch_array([g]), config)

    def boxes():
        out = []
        for b in _flag(model, "GetBodies2").GetBodies2(0, True) or ():
            b = _flag(b, "GetBodyBox")
            out.append(([round(v * 1000, 2) for v in b.GetBodyBox()], b))
        return out

    before = boxes()
    xb = [b for box, b in before if box[3] - box[0] > 200][0]
    yb = [b for box, b in before if box[4] - box[1] > 200][0]
    model.ClearSelection2(True)
    f = fm.InsertWeldmentTrimFeature2(cond, 0, 0.0, _dispatch_array([xb]), _dispatch_array([yb]))
    print("separate" if separate else "one group", "x first" if x_first else "y first", "cond", cond,
          f and f.Name, "before", [box[0] for box, _b in before], [box[1] for box, _b in before],
          "after", [box[0] for box, _b in boxes()], [box[1] for box, _b in boxes()])


async def tri(a, rails_corner, rails_as_chain, leg_cond):
    """Rails x (0..400) and z (-300..0) meeting at the origin, plus a leg up from it."""
    assert (await a.create_part()).is_success
    model = a.currentModel
    assert (await a.create_3d_sketch()).is_success
    sm = a.currentSketchManager
    zs = sm.CreateLine(0, 0, -0.3, 0, 0, 0)
    xs = sm.CreateLine(0, 0, 0, 0.4, 0, 0)
    leg = sm.CreateLine(0, 0, 0, 0.1, 0.3, -0.1)
    names = [str(_flag(s_, "GetName").GetName()) for s_ in (zs, xs, leg)]
    assert (await a.exit_sketch()).is_success
    segs = a._wm_segments("3DSketch1")
    _root, standards = a._wm_library("ansi inch", "square tube")
    path, config = resolve_profile(standards, "square tube", "2 x 2 x 0.25")
    fm = _flag(model.FeatureManager, "InsertWeldmentFeature",
               "CreateStructuralMemberGroup", "InsertStructuralWeldment5",
               "InsertWeldmentTrimFeature2")
    fm.InsertWeldmentFeature()

    def group(keys, corner):
        g = fm.CreateStructuralMemberGroup()
        g.Segments = _dispatch_array([segs[k] for k in keys])
        g.ApplyCornerTreatment = corner != 0
        if corner:
            g.CornerTreatmentType = corner
        return g

    if rails_as_chain:
        fm.InsertStructuralWeldment5(path, 1, True, _dispatch_array([group(names[:2], rails_corner)]), config)
    else:
        fm.InsertStructuralWeldment5(path, 1, True, _dispatch_array([group([names[0]], 0), group([names[1]], 0)]), config)
    fm.InsertStructuralWeldment5(path, 1, True, _dispatch_array([group([names[2]], 0)]), config)

    def boxes():
        out = []
        for b in _flag(model, "GetBodies2").GetBodies2(0, True) or ():
            b = _flag(b, "GetBodyBox", "GetMassProperties")
            out.append(([round(v * 1000, 2) for v in b.GetBodyBox()], round(b.GetMassProperties(1.0)[3] * 1e9, 1), b))
        return out

    before = boxes()
    legb = [b for box, v, b in before if box[4] - box[1] > 200][0]
    xb = [b for box, v, b in before if box[3] - box[0] > 300][0]
    model.ClearSelection2(True)
    f = fm.InsertWeldmentTrimFeature2(leg_cond, 0, 0.0, _dispatch_array([legb]), _dispatch_array([xb]))
    after = boxes()
    print("rails", "chain" if rails_as_chain else "2 groups", "corner", rails_corner, "leg cond", leg_cond,
          f and f.Name, "leg vol", [v for box, v, b in before if box[4] - box[1] > 200], "->",
          [v for box, v, b in after if box[4] - box[1] > 200])


async def main() -> None:
    a = PyWin32Adapter({})
    await a.connect()
    for chain, corner_ in ((False, 0), (True, 0), (True, 1), (True, 2)):
        for cond in (2, 1):
            await tri(a, corner_, chain, cond)


if __name__ == "__main__":
    asyncio.run(main())
