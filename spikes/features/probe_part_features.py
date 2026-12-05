r"""Probe: part features (add-part-features, task 1.1).

One case per process, in process through the adapter:

    $env:PYTHONPATH = "src"
    .venv\Scripts\python.exe -u spikes\features\probe_part_features.py <case>

Blocks are built with the adapter's own tools; the new calls are made raw
and printed as SOLIDWORKS returns them, with the volume, body count and
feature count before and after. Parts are closed without saving.

- ``shell``: a 50 x 40 x 30 block (Top Plane, up +Y), top face removed,
  2 mm inward (``PROBE_OUTWARD=1`` outward). Hand inward: 13 632 mm3.
- ``draft``: a 40 x 40 x 20 block, the four sides drafted 5 deg about the
  bottom face (``PROBE_FLIP=1`` flips). Hand narrowing up: 29 282 mm3;
  widening up: 31 093 mm3.
- ``rib``: an L of two plates (60 x 5 and 5 x 55, 40 deep along +Z), a line
  across the inside corner at z = 20 making a 20 x 20 triangle, 3 mm both
  sides. Hand: +600 mm3.
- ``pattern``: a 100 x 40 x 5 plate with a 6 mm cut hole at (10, 20); a
  linear pattern of 4 at 20 mm along the bottom edge (``PROBE_DIR`` edge,
  plane or axis; ``PROBE_GRID=1`` adds 2 at 15 mm in y). Hand: 3 more holes,
  -424.1 mm3 (grid: 5 more, -706.9).
- ``hole``: a 60 x 40 x 20 block, Hole Wizard on the top face
  (``PROBE_HOLE`` simple, tapped, cbore, csink): simple 10 mm through; M6
  tapped 12 mm deep; M6 counterbore and countersink through.
- ``thread``: a 20 mm shaft 60 mm long; an M20 cosmetic thread 30 mm on its
  end edge. Volume unchanged.
- ``combine``: two 20 mm cubes overlapping 10 mm in x as separate bodies;
  ``PROBE_OP`` add, cut, common. Hand: 12 000 / 4 000 / 4 000 mm3.
- ``split``: a 40 x 20 x 20 block centred on the Right Plane, split by it.
  Hand: two bodies of 8 000 mm3.
"""

from __future__ import annotations

import asyncio
import glob
import math
import os
import sys

from solidworks_mcp.adapters.base import ExtrusionParameters
from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter
from solidworks_mcp.adapters.solidworks.face_selection import FaceEdgeSelector
from solidworks_mcp.adapters.solidworks.features import _feature_count, _null_callout
from solidworks_mcp.adapters.solidworks.io import _sw_type_info

CASES = ("shell", "draft", "rib", "pattern", "hole", "thread", "combine", "split", "holes")


def p(*a):
    print(*a, flush=True)


def template(kind="Part.PRTDOT"):
    found = sorted(
        glob.glob(rf"C:\ProgramData\SOLIDWORKS\SOLIDWORKS 20*\templates\{kind}")
    )
    return found[-1] if found else None


def tryp(label, fn):
    try:
        got = fn()
        p(label, got)
        return got
    except Exception as exc:  # noqa: BLE001 - a probe reports every failure
        p(label, "raised", repr(exc)[:300])
        return None


async def extrude(a, plane, shapes, depth, merge=True):
    assert (await a.create_sketch(plane)).is_success
    for kind, args in shapes:
        call = {"rect": a.add_rectangle, "circle": a.add_circle, "line": a.add_line}[
            kind
        ]
        r = await call(*args)
        assert r.is_success, r.error
    assert (await a.exit_sketch()).is_success
    r = await a.create_extrusion(ExtrusionParameters(depth=depth, merge_result=merge))
    assert r.is_success, r.error


async def state(a, label):
    r = await a.get_body_mass_properties()
    d = r.data or {}
    bodies = d.get("bodies") or []
    total = sum(b.get("volume_mm3") or 0 for b in bodies)
    p(
        f"[{label}] volume {round(total, 3)} mm3, bodies {[round(b.get('volume_mm3') or 0, 3) for b in bodies]}, features {_feature_count(a)}"
    )
    return total, len(bodies)


def model(a):
    return _sw_type_info.flagged(a.currentModel, "IModelDoc2")


def fm(a):
    return _sw_type_info.flagged(a.currentModel.FeatureManager, "IFeatureManager")


def newest(a):
    m = model(a)
    f = a._attempt(lambda: m.FeatureByPositionReverse(0))
    if f is None:
        return None
    name = a._attempt(lambda: f.Name)
    kind = a._attempt(lambda: _sw_type_info.flagged(f, "IFeature").GetTypeName2())
    return f"{name} ({kind})"


def faces(a):
    return FaceEdgeSelector(a).faces()


def by_normal(a, n, at=None):
    """Planar faces with outward normal ``n``; ``at`` (axis, value mm) filters."""
    out = []
    for f in faces(a):
        if all(abs(x - y) < 1e-6 for x, y in zip(f.normal, n, strict=True)):
            if at is None or abs(f.center[at[0]] * 1000 - at[1]) < 1e-3:
                out.append(f)
    return out


def select(a, entities, mark, append):
    m = model(a)
    mgr = _sw_type_info.flagged(m.SelectionManager, "ISelectionMgr")
    data = mgr.CreateSelectData()
    data.Mark = mark
    ok = []
    for i, e in enumerate(entities):
        handle = getattr(e, "handle", e)
        ent = _sw_type_info.flagged(handle, "IEntity")
        ok.append(
            bool(
                a._attempt(
                    lambda ent=ent, i=i: ent.Select4(append or i > 0, data),
                    default=False,
                )
            )
        )
    return ok


def clear(a):
    a._attempt(lambda: model(a).ClearSelection2(True))


def by_id(a, name, kind, mark, append, x=0.0, y=0.0, z=0.0):
    ext = a.currentModel.Extension
    return a._attempt(
        lambda: ext.SelectByID2(name, kind, x, y, z, append, mark, _null_callout(), 0),
        default="X",
    )


# ---- cases ---------------------------------------------------------------------


async def case_shell(a):
    await extrude(a, "Top", [("rect", (-25, -20, 25, 20))], 30)
    await state(a, "before")
    top = by_normal(a, (0.0, 1.0, 0.0))
    p("top faces", len(top))
    outward = os.environ.get("PROBE_OUTWARD") == "1"
    for mark in (0, 1):
        clear(a)
        p("select top mark", mark, select(a, top, mark, False))
        tryp(
            f"  InsertFeatureShell(0.002, {outward})",
            lambda: model(a).InsertFeatureShell(0.002, outward),
        )
        p("  newest", newest(a))
        v, n = await state(a, f"after mark {mark}")
        if abs(v - 60000.0) > 1:
            break
    p(
        "HAND inward 13632; outward 54*44*32 - 50*40*30 + 60000 =",
        54 * 44 * 32 - 50 * 40 * 28 - 0,
    )


async def case_draft(a):
    await extrude(a, "Top", [("rect", (-20, -20, 20, 20))], 20)
    await state(a, "before")
    bottom = by_normal(a, (0.0, -1.0, 0.0))
    sides = [f for f in faces(a) if f.is_planar and abs(f.normal[1]) < 1e-6]
    p("bottom", len(bottom), "sides", len(sides))
    flip = os.environ.get("PROBE_FLIP") == "1"
    for neutral_mark, face_mark in ((1, 2), (2, 1), (0, 0)):
        clear(a)
        p(
            f"marks neutral {neutral_mark} faces {face_mark}",
            select(a, bottom, neutral_mark, False),
            select(a, sides, face_mark, True),
        )
        f = tryp(
            f"  InsertMultiFaceDraft(5 deg, flip {flip}, False, 0, False, False)",
            lambda: fm(a).InsertMultiFaceDraft(
                math.radians(5), flip, False, 0, False, False
            ),
        )
        p("  newest", newest(a))
        v, _n = await state(a, "after")
        if f is not None and abs(v - 32000.0) > 1:
            break
    t = 40 - 2 * 20 * math.tan(math.radians(5))
    w = 40 + 2 * 20 * math.tan(math.radians(5))
    p(
        "HAND narrowing",
        20 / 3 * (1600 + t * t + 40 * t),
        "widening",
        20 / 3 * (1600 + w * w + 40 * w),
    )


async def case_rib(a):
    await extrude(a, "Front", [("rect", (0, 0, 60, 5))], 40)
    await extrude(a, "Front", [("rect", (0, 5, 5, 60))], 40)
    before, _n = await state(a, "before")
    pl = await a.create_reference_plane("Front Plane", offset=20)
    p("plane", pl.status, pl.data)
    assert (await a.create_sketch(pl.data["name"])).is_success
    assert (await a.add_line(5, 25, 25, 5)).is_success
    assert (await a.exit_sketch()).is_success
    sketch = newest(a)
    p("sketch", sketch)
    rev = os.environ.get("PROBE_REVERSE") == "1"
    both = os.environ.get("PROBE_ONE") != "1"
    for normal in (False, True):
        clear(a)
        name = sketch.split(" (")[0]
        p("select sketch", by_id(a, name, "SKETCH", 0, False))
        tryp(
            f"  InsertRib(both {both}, False, 0.003, 0, rev {rev}, False, False, 0, normal {normal}, False)",
            lambda: fm(a).InsertRib(
                both, False, 0.003, 0, rev, False, False, 0.0, normal, False
            ),
        )
        p("  newest", newest(a))
        v, _n = await state(a, "after")
        p("  delta", round(v - before, 3), "HAND +600")
        if abs(v - before) > 1:
            break


async def case_pattern(a):
    await extrude(a, "Front", [("rect", (0, 0, 100, 40))], 5)
    assert (await a.create_sketch("Front")).is_success
    assert (await a.add_circle(10, 20, 3)).is_success
    assert (await a.exit_sketch()).is_success
    r = await a.create_cut_extrude(
        ExtrusionParameters(depth=5, end_condition="ThroughAllBoth")
    )
    p("cut", r.status, r.error)
    seed = newest(a).split(" (")[0]
    before, _n = await state(a, "before")
    how = os.environ.get("PROBE_DIR", "edge")
    grid = os.environ.get("PROBE_GRID") == "1"
    clear(a)
    if how == "edge":
        sel = FaceEdgeSelector(a)
        bottom = by_normal(a, (0.0, -1.0, 0.0))
        edges = [
            e
            for e, info in sel.edges(bottom, "linear")
            if abs(
                (info.get("start_mm") or [0, 0, 0])[2]
                - (info.get("end_mm") or [0, 0, 0])[2]
            )
            < 1e-6
            and abs((info.get("start_mm") or [0, 0, 0])[2]) < 1e-6
        ]
        p("bottom edges along x at z 0", len(edges))
        p("select edge mark 1", select(a, edges[:1], 1, False))
        dname = ""
    elif how == "plane":
        p("select Right Plane mark 1", by_id(a, "Right Plane", "PLANE", 1, False))
        dname = "Right Plane"
    else:
        ax = await a.create_axis("x")
        dname = ax.data["name"]
        clear(a)
        p("select axis mark 1", by_id(a, dname, "AXIS", 1, False))
    if grid:
        p("select Top Plane mark 2", by_id(a, "Top Plane", "PLANE", 2, True))
    p("select seed mark 4", by_id(a, seed, "BODYFEATURE", 4, True))
    n2, s2 = (2, 0.015) if grid else (1, 0.01)
    d2 = "Top Plane" if grid else ""
    f = tryp(
        f"  FeatureLinearPattern5(4, 0.02, {n2}, {s2}, dname {dname!r}, d2 {d2!r})",
        lambda: fm(a).FeatureLinearPattern5(
            4,
            0.02,
            n2,
            s2,
            os.environ.get("PROBE_FLIP") == "1",
            False,
            dname,
            d2,
            False,
            False,
            False,
            False,
            False,
            False,
            False,
            False,
            False,
            False,
            0.0,
            0.0,
            False,
            False,
        ),
    )
    p("  newest", newest(a), "returned", f is not None)
    v, _n = await state(a, "after")
    hole = math.pi * 9 * 5
    p("  delta", round(v - before, 3), "HAND", -3 * hole, "grid", -7 * hole)


async def case_hole(a):
    await extrude(a, "Top", [("rect", (-30, -20, 30, 20))], 20)
    before, _n = await state(a, "before")
    kind = os.environ.get("PROBE_HOLE", "simple")
    std = 8  # ISO
    table = {
        "simple": (2, std, 143, ["Ø10.0", "Ø10", "10.0", "10"], 1, 0.010, 0.0),
        "simpleblind": (2, std, 143, ["Ø10.0"], 0, 0.010, 0.012),
        "tapped": (4, std, 147, ["M6x1.0", "M6", "M6 x 1.0"], 0, 0.005, 0.012),
        "cbore": (0, std, 139, ["M6"], 1, 0.0066, 0.0),
        "csink": (1, std, 141, ["M6"], 1, 0.0066, 0.0),
    }
    gtype, sidx, ftype, sizes, end, dia, depth = table[kind]
    sizes = os.environ.get("PROBE_SIZES", "|".join(sizes)).split("|")
    values = [0.0] * 12
    for i, v in enumerate(filter(None, os.environ.get("PROBE_VALUES", "").split(","))):
        values[i] = float(v)
    p("values", values)
    f = None
    for mark in (0, 1):
        for size in sizes:
            clear(a)
            sel = by_id(a, "", "FACE", mark, False, -0.015, 0.020, 0.0)
            f = tryp(
                f"  mark {mark} sel {sel} HoleWizard5({gtype}, {sidx}, {ftype}, {size!r}, end {end}, dia {dia}, depth {depth})",
                lambda size=size: fm(a).HoleWizard5(
                    gtype,
                    sidx,
                    ftype,
                    size,
                    end,
                    dia,
                    depth,
                    float(os.environ.get("PROBE_LENGTH", "-1")),
                    *values,
                    "",
                    False,
                    True,
                    True,
                    True,
                    True,
                    False,
                ),
            )
            if f is not None:
                break
        if f is not None:
            break
    p("  newest", newest(a), "returned", f is not None)
    if f is not None:
        feat = _sw_type_info.flagged(f, "IFeature")
        data = a._attempt(lambda: feat.GetDefinition())
        if data is not None:
            wd = _sw_type_info.flagged(data, "IWizardHoleFeatureData2")
            for key in (
                "Type",
                "Standard",
                "FastenerType",
                "FastenerSize",
                "EndCondition",
                "Diameter",
                "Depth",
                "ThruHoleDiameter",
                "ThruHoleDepth",
                "TapDrillDiameter",
                "TapDrillDepth",
                "ThreadDiameter",
                "ThreadDepth",
                "CounterBoreDiameter",
                "CounterBoreDepth",
                "CounterSinkDiameter",
                "CounterSinkAngle",
                "DrillAngle",
                "CosmeticThreadType",
            ):
                tryp(f"    {key}", lambda k=key: getattr(wd, k))
        sub = a._attempt(lambda: feat.GetFirstSubFeature())
        while sub is not None:
            p(
                "    sub",
                a._attempt(lambda s=sub: s.Name),
                a._attempt(
                    lambda s=sub: _sw_type_info.flagged(s, "IFeature").GetTypeName2()
                ),
            )
            sub = a._attempt(
                lambda s=sub: _sw_type_info.flagged(s, "IFeature").GetNextSubFeature()
            )
    if f is not None and os.environ.get("PROBE_EDIT") == "1":
        feat = _sw_type_info.flagged(f, "IFeature")
        data = _sw_type_info.flagged(feat.GetDefinition(), "IWizardHoleFeatureData2")
        await state(a, "before edit")
        p(
            "  AccessSelections",
            a._attempt(
                lambda: data.AccessSelections(a.currentModel, _null_callout()),
                default="X",
            ),
        )
        for key, val in (
            ("ThreadDiameter", 0.006),
            ("ThreadDepth", 0.010),
            ("CosmeticThreadType", 1),
        ):
            tryp(f"  set {key}", lambda k=key, v=val: setattr(data, k, v))
        tryp(
            "  ModifyDefinition",
            lambda: feat.ModifyDefinition(data, a.currentModel, _null_callout()),
        )
        data = _sw_type_info.flagged(feat.GetDefinition(), "IWizardHoleFeatureData2")
        for key in (
            "TapDrillDiameter",
            "TapDrillDepth",
            "ThreadDiameter",
            "ThreadDepth",
            "CosmeticThreadType",
        ):
            tryp(f"    {key}", lambda k=key: getattr(data, k))
    v, _n = await state(a, "after")
    p(
        "  delta",
        round(v - before, 3),
        "HAND simple",
        -math.pi * 25 * 20,
        "tap drill 5x12 + 118 deg point",
        -(math.pi * 6.25 * 12 + math.pi / 3 * 6.25 * 2.5 / math.tan(math.radians(59))),
    )


async def case_thread(a):
    await extrude(a, "Right", [("circle", (0, 0, 10))], 60)
    before, _n = await state(a, "before")
    end = by_normal(a, (1.0, 0.0, 0.0))
    sel = FaceEdgeSelector(a)
    edges = [e for e, info in sel.edges(end, "circular")]
    p("end edges", len(edges))
    clear(a)
    p("select edge mark 0", select(a, edges[:1], 0, False))
    f = tryp(
        "  InsertCosmeticThread3(8 ISO, 'Machine Threads', 'M20', 0.0175, 0 blind, 0.030, '')",
        lambda: fm(a).InsertCosmeticThread3(
            8, "Machine Threads", "M20", 0.0175, 0, 0.030, ""
        ),
    )
    p("  newest", newest(a), "returned", f is not None)
    if f is not None:
        data = a._attempt(lambda: _sw_type_info.flagged(f, "IFeature").GetDefinition())
        if data is not None:
            ct = _sw_type_info.flagged(data, "ICosmeticThreadFeatureData")
            for key in (
                "ThreadCallout",
                "Size",
                "Standard",
                "StandardType",
                "Diameter",
                "BlindDepth",
                "ApplyThread",
                "ConfigurationOption",
            ):
                tryp(f"    {key}", lambda k=key: getattr(ct, k))
    v, _n = await state(a, "after")
    p("  delta", round(v - before, 3), "HAND 0")


async def case_combine(a):
    await extrude(a, "Front", [("rect", (0, 0, 20, 20))], 20)
    await extrude(a, "Front", [("rect", (10, 0, 30, 20))], 20, merge=False)
    await state(a, "before")
    part = _sw_type_info.flagged(a.currentModel, "IPartDoc")
    bodies = list(part.GetBodies2(0, True))
    p("bodies", len(bodies))
    op = os.environ.get("PROBE_OP", "add")
    code = {"add": 15903, "cut": 15902, "common": 15901}[op]
    import pythoncom
    from win32com.client import VARIANT

    if op == "cut":
        tools = VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_DISPATCH, bodies[1:])
        f = tryp(
            f"  InsertCombineFeature({code} {op}, body0, [body1])",
            lambda: fm(a).InsertCombineFeature(code, bodies[0], tools),
        )
    else:
        tools = VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_DISPATCH, bodies)
        f = tryp(
            f"  InsertCombineFeature({code} {op}, null, [body0, body1])",
            lambda: fm(a).InsertCombineFeature(code, _null_callout(), tools),
        )
    p("  newest", newest(a), "returned", f is not None)
    await state(a, "after")
    p("HAND add 12000, cut 4000, common 4000")


async def case_split(a):
    await extrude(a, "Front", [("rect", (-20, -10, 20, 10))], 20)
    await state(a, "before")
    clear(a)
    p("select Right Plane mark 1", by_id(a, "Right Plane", "PLANE", 1, False))
    bodies = tryp("  PreSplitBody()", lambda: fm(a).PreSplitBody())
    if bodies:
        bodies = list(bodies)
        p("  bodies to mark", len(bodies))
        import pythoncom
        from win32com.client import VARIANT

        marks = VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_DISPATCH, bodies)
        empty = VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_VARIANT, [])
        empty_s = VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_BSTR, [])
        n = len(bodies)
        nulls = VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_DISPATCH, [None] * n)
        blanks = VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_BSTR, [""] * n)
        variants = [
            (
                "PostSplitBody2 per-body nulls",
                lambda: fm(a).PostSplitBody2(marks, False, nulls, blanks, ""),
            ),
            (
                "PostSplitBody per-body nulls",
                lambda: fm(a).PostSplitBody(marks, False, nulls, blanks),
            ),
            (
                "PostSplitBody2 empty",
                lambda: fm(a).PostSplitBody2(marks, False, empty, empty_s, ""),
            ),
            (
                "PostSplitBody2 Empty",
                lambda: fm(a).PostSplitBody2(
                    marks, False, pythoncom.Empty, pythoncom.Empty, ""
                ),
            ),
            (
                "PostSplitBody2 None",
                lambda: fm(a).PostSplitBody2(marks, False, None, None, ""),
            ),
            (
                "PostSplitBody Empty",
                lambda: fm(a).PostSplitBody(
                    marks, False, pythoncom.Empty, pythoncom.Empty
                ),
            ),
        ]
        only = os.environ.get("PROBE_VARIANT")
        for label, call in variants:
            if only and only not in label:
                continue
            f = tryp(f"  {label}", call)
            p("  newest", newest(a), "returned", f is not None)
            _v, n = await state(a, "after " + label)
            if n > 1:
                break
    await state(a, "after")
    p("HAND two bodies of 8000")


async def case_holes(a):
    """Two holes from one HoleWizard5: a point added to its position sketch."""
    await extrude(a, "Top", [("rect", (-30, -20, 30, 20))], 20)
    before, _n = await state(a, "before")
    clear(a)
    p("select top at (-15, 20, 0)", by_id(a, "", "FACE", 0, False, -0.015, 0.020, 0.0))
    values = [0.0] * 12
    f = tryp("  HoleWizard5 simple 10 through", lambda: fm(a).HoleWizard5(2, 8, 143, "Ø10.0", 1, 0.010, 0.0, -1.0, *values, "", False, True, True, True, True, False))
    if f is None:
        return
    feat = _sw_type_info.flagged(f, "IFeature")
    hole_name = a._attempt(lambda: feat.Name)
    await state(a, "one hole")
    # the position sketch: the sub-feature sketch holding sketch points
    subs = []
    sub = a._attempt(lambda: feat.GetFirstSubFeature())
    while sub is not None:
        subs.append(sub)
        sub = a._attempt(lambda s=sub: _sw_type_info.flagged(s, "IFeature").GetNextSubFeature())
    position = None
    for sub in subs:
        sk = a._attempt(lambda s=sub: _sw_type_info.flagged(_sw_type_info.flagged(s, "IFeature").GetSpecificFeature2(), "ISketch"))
        pts = a._attempt(lambda k=sk: list(k.GetSketchPoints2() or []), default=[]) if sk is not None else []
        p("  sub", a._attempt(lambda s=sub: s.Name), "points", len(pts))
        if pts and position is None:
            position = (sub, sk)
    if position is None:
        p("no position sketch")
        return
    sub, sk = position
    m = model(a)
    clear(a)
    p("  select position sketch", a._attempt(lambda: _sw_type_info.flagged(sub, "IFeature").Select2(False, 0), default="X"))
    p("  EditSketch", tryp("    EditSketch", lambda: m.EditSketch()))
    xform = a._attempt(lambda: sk.ModelToSketchTransform)
    import pythoncom
    from win32com.client import VARIANT

    from solidworks_mcp.adapters.solidworks.com_utils import flag

    math_util = a.swApp.GetMathUtility()
    flag(a, math_util, "CreatePoint")
    pt = math_util.CreatePoint(VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_R8, [0.015, 0.020, 0.0]))
    flag(a, pt, "MultiplyTransform")
    local = list(pt.MultiplyTransform(xform).ArrayData)
    p("  model (15, 20, 0) mm -> sketch", [round(c * 1000, 4) for c in local])
    mgr = _sw_type_info.flagged(m.SketchManager, "ISketchManager")
    flag(a, mgr, "CreatePoint", "InsertSketch")
    tryp("  CreatePoint", lambda: mgr.CreatePoint(local[0], local[1], 0.0))
    tryp("  InsertSketch(True) to exit", lambda: mgr.InsertSketch(True))
    tryp("  EditRebuild3", lambda: m.EditRebuild3())
    pts = a._attempt(lambda: list(sk.GetSketchPoints2() or []), default=[])
    p("  points now", len(pts), [(round(a._attempt(lambda q=q: q.X) * 1000, 3), round(a._attempt(lambda q=q: q.Y) * 1000, 3)) for q in pts])
    v, _n = await state(a, "two holes")
    r = await a.get_body_mass_properties()
    p("  centre of mass", [b.get("center_of_mass_mm") for b in (r.data or {}).get("bodies", [])])
    p("  feature still", hole_name, newest(a))
    p("HAND two holes", before - 2 * math.pi * 25 * 20, "COM x 0 if the second hole is at x = 15")


async def main(case):
    a = PyWin32Adapter({})
    await a.connect()
    try:
        assert (await a.create_part(template=template())).is_success
        title = a._attempt(lambda: a._get_attr_or_call(a.currentModel, "GetTitle"))
        try:
            await globals()[f"case_{case}"](a)
        finally:
            p("close", title, a._attempt(lambda: a.swApp.CloseDoc(title), default="X"))
    finally:
        await a.disconnect()


if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in CASES:
        sys.exit(f"usage: probe_part_features.py {{{'|'.join(CASES)}}}")
    asyncio.run(main(sys.argv[1]))
