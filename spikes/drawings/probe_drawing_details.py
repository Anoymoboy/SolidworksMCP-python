r"""Probe: drawing details (add-drawing-details, task 1.1).

One case per process, in process through the adapter:

    $env:PYTHONPATH = "src"
    .venv\Scripts\python.exe -u spikes\drawings\probe_drawing_details.py <case>

A 60 x 40 mm rectangle on the Front Plane extruded 10 mm, with a 10 mm hole
cut through its centre (30, 20), is built with the adapter's own tools and
saved to a scratch folder; a new drawing gets a front view of it at 1:1 near
(150, 150) mm on the sheet. The new calls are made raw and printed as
SOLIDWORKS returns them. Documents are closed without saving.

Cases: transform, section, detail, projected, dims, callout, sheet, title,
inspect.
"""

from __future__ import annotations

import asyncio
import glob
import math
import os
import sys
import tempfile

from solidworks_mcp.adapters.base import ExtrusionParameters
from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter
from solidworks_mcp.adapters.solidworks.com_utils import flag
from solidworks_mcp.adapters.solidworks.io import (
    _resolve_drawing_view,
    _sw_type_info,
    _view_names,
)

CASES = (
    "transform",
    "section",
    "detail",
    "projected",
    "dims",
    "callout",
    "sheet",
    "title",
    "inspect",
    "detail2",
    "projected2",
    "detail3",
    "sheet2",
    "detaildim",
    "entities",
    "sheet3",
    "title3",
)
SCRATCH = os.path.join(tempfile.gettempdir(), "sw_probe_drawings")


def p(*a):
    print(*a, flush=True)


def template(kind):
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


def mm(values):
    return None if values is None else [round(float(v) * 1000.0, 3) for v in values]


async def plate(a, path, wizard=False):
    assert (await a.create_part(template=template("Part.PRTDOT"))).is_success
    assert (await a.create_sketch("Front")).is_success
    assert (await a.add_rectangle(0, 0, 60, 40)).is_success
    assert (await a.exit_sketch()).is_success
    r = await a.create_extrusion(ExtrusionParameters(depth=10))
    assert r.is_success, r.error
    if wizard:
        r = await a.add_hole([[30, 20, 10]], "simple", diameter_mm=10)
        p("add_hole", r.is_success, r.error)
    else:
        assert (await a.create_sketch("Front")).is_success
        assert (await a.add_circle(30, 20, 5)).is_success
        assert (await a.exit_sketch()).is_success
        r = await a.create_cut_extrude(
            ExtrusionParameters(depth=10, end_condition="ThroughAllBoth")
        )
        p("cut", r.is_success, r.error)
    os.makedirs(SCRATCH, exist_ok=True)
    saved = await a.save_file(path)
    assert saved.is_success, saved.error
    title = a._attempt(lambda: a._get_attr_or_call(a.currentModel, "GetTitle"))
    return title


def drawing(a):
    d = _sw_type_info.flagged(a.currentModel, "IDrawingDoc")
    flag(
        a,
        d,
        "CreateSectionViewAt5",
        "CreateDetailViewAt4",
        "CreateUnfoldedViewAt3",
        "ActivateView",
        "AddHoleCallout2",
        "AutoDimension",
        "SetupSheet5",
        "GetCurrentSheet",
        "GetFirstView",
        "NewSheet4",
    )
    return d


def model(a):
    m = _sw_type_info.flagged(a.currentModel, "IModelDoc2")
    flag(a, m, "ClearSelection2", "EditRebuild3", "ForceRebuild3", "AddDimension2", "GetTitle")
    return m


def view(a, name):
    v = _sw_type_info.flagged(_resolve_drawing_view(a, drawing(a), name), "IView")
    flag(
        a,
        v,
        "GetOutline",
        "GetXform",
        "GetDisplayDimensions",
        "GetFirstAnnotation3",
        "GetFirstNote",
        "GetVisibleEntities2",
        "GetVisibleEntityCount2",
        "SelectEntity",
        "GetName2",
        "GetOrientationName",
        "GetReferencedModelName",
        "GetBaseView",
        "IGetBaseView",
    )
    return v


def describe(a, name):
    v = view(a, name)
    return {
        "name": name,
        "type": a._attempt(lambda: v.Type),
        "outline_mm": mm(a._attempt(lambda: v.GetOutline())),
        "position_mm": mm(a._attempt(lambda: v.Position)),
        "scale": a._attempt(lambda: v.ScaleDecimal),
        "scale_ratio": a._attempt(lambda: list(v.ScaleRatio)),
        "orientation": a._attempt(lambda: v.GetOrientationName()),
        "model": a._attempt(lambda: v.GetReferencedModelName()),
        "parent": a._attempt(lambda: v.GetBaseView().Name),
    }


def views(a):
    return _view_names(a, drawing(a))


def to_sheet(a, name, point_mm):
    """Model point (mm) -> sheet point (mm): t + scale * R . p (ModelToViewTransform)."""
    v = view(a, name)
    d = list(v.ModelToViewTransform.ArrayData)
    r, t, k = d[0:9], d[9:12], d[12]
    x, y, z = (c / 1000.0 for c in point_mm)
    # Row-vector convention (SOLIDWORKS math transforms): p' = p . R
    sx = t[0] + k * (x * r[0] + y * r[3] + z * r[6])
    sy = t[1] + k * (x * r[1] + y * r[4] + z * r[7])
    return [round(sx * 1000.0, 3), round(sy * 1000.0, 3)]


async def setup(a, wizard=False, scale=1.0):
    path = os.path.join(SCRATCH, "probe_plate_wizard.SLDPRT" if wizard else "probe_plate.SLDPRT")
    part_title = await plate(a, path, wizard)
    r = await a.create_drawing(template=template("Drawing.DRWDOT"))
    p("create_drawing", r.is_success, r.error)
    r = await a.create_drawing_view(
        {"model_path": path, "orientation": "front", "position_x": 150, "position_y": 150, "scale": scale}
    )
    p("front view", r.is_success, r.data, r.error)
    front = views(a)[0]
    p("views", views(a))
    p("front", describe(a, front))
    return path, part_title, front


async def case_transform(a):
    _, _, front = await setup(a)
    v = view(a, front)
    tryp("ModelToViewTransform.ArrayData", lambda: [round(x, 6) for x in v.ModelToViewTransform.ArrayData])
    tryp("GetXform", lambda: [round(x, 6) for x in v.GetXform()])
    for pt in ([0, 0, 0], [60, 0, 0], [60, 40, 0], [0, 40, 10], [30, 20, 5]):
        tryp(f"  model {pt} -> sheet mm", lambda pt=pt: to_sheet(a, front, pt))
    sheet = drawing(a).GetCurrentSheet()
    p("sheet props", tryp("  GetProperties2", lambda: list(sheet.GetProperties2)))
    tryp("set view scale 1:2", lambda: setattr(v, "ScaleRatio", [1.0, 2.0]))
    model(a).EditRebuild3()
    p("front at 1:2", describe(a, front))
    for pt in ([0, 0, 0], [60, 40, 0], [30, 20, 5]):
        tryp(f"  model {pt} -> sheet mm at 1:2", lambda pt=pt: to_sheet(a, front, pt))


def sketch_line_in(a, name, start_mm, end_mm):
    d = drawing(a)
    tryp(f"ActivateView({name})", lambda: d.ActivateView(name))
    sm = model(a).SketchManager
    flag(a, sm, "CreateLine", "CreateCircleByRadius", "CreateCircle")
    return tryp(
        f"  CreateLine {start_mm} -> {end_mm} (sheet mm)",
        lambda: sm.CreateLine(start_mm[0] / 1000, start_mm[1] / 1000, 0, end_mm[0] / 1000, end_mm[1] / 1000, 0),
    )


async def case_section(a):
    _, _, front = await setup(a)
    centre = to_sheet(a, front, [30, 20, 5])
    p("hole centre on sheet", centre)
    out = describe(a, front)["outline_mm"]
    line = sketch_line_in(a, front, [centre[0], out[1] - 5], [centre[0], out[3] + 5])
    tryp("  line selected?", lambda: line.Select4(False, None) if line else None)
    for options in (0,):
        v = tryp(
            f"CreateSectionViewAt5(x+120, options {options})",
            lambda o=options: drawing(a).CreateSectionViewAt5(
                (centre[0] + 120) / 1000, centre[1] / 1000, 0, "A", o, None, 0
            ),
        )
        p("  returned", type(v).__name__ if v is not None else None)
    p("views", views(a))
    for name in views(a):
        p("  ", describe(a, name))


async def case_detail(a):
    _, _, front = await setup(a)
    centre = to_sheet(a, front, [30, 20, 5])
    d = drawing(a)
    tryp(f"ActivateView({front})", lambda: d.ActivateView(front))
    sm = model(a).SketchManager
    flag(a, sm, "CreateCircleByRadius")
    tryp("  CreateCircleByRadius r 8 mm (sheet)", lambda: sm.CreateCircleByRadius(centre[0] / 1000, centre[1] / 1000, 0, 0.008))
    v = tryp(
        "CreateDetailViewAt4(2:1)",
        lambda: d.CreateDetailViewAt4((centre[0] + 120) / 1000, (centre[1] - 80) / 1000, 0, 0, 2.0, 1.0, "B", 0, True, False, False, 0),
    )
    p("  returned", type(v).__name__ if v is not None else None)
    p("views", views(a))
    for name in views(a):
        p("  ", describe(a, name))


async def case_detail2(a):
    _, _, front = await setup(a)
    centre = to_sheet(a, front, [30, 20, 5])
    d = drawing(a)
    for radius, scale, label, dy in ((6, 4.0, "C", -80), (12, 2.0, "D", 80)):
        tryp(f"ActivateView({front})", lambda: d.ActivateView(front))
        sm = model(a).SketchManager
        flag(a, sm, "CreateCircleByRadius")
        seg = tryp(f"  CreateCircleByRadius r {radius} mm (sheet)", lambda r=radius: sm.CreateCircleByRadius(centre[0] / 1000, centre[1] / 1000, 0, r / 1000))
        if seg is not None:
            tryp("    circle radius (m)", lambda: seg.GetCircleParams2() if hasattr(seg, "GetCircleParams2") else None)
        v = tryp(f"CreateDetailViewAt4({scale}:1)", lambda sc=scale, lb=label, y=dy: d.CreateDetailViewAt4((centre[0] + 130) / 1000, (centre[1] + y) / 1000, 0, 0, sc, 1.0, lb, 0, True, False, False, 0))
    for name in views(a):
        p("  ", describe(a, name))


async def case_detail3(a):
    import time

    _, _, front = await setup(a)
    centre = to_sheet(a, front, [30, 20, 5])
    d = drawing(a)
    tryp(f"ActivateView({front})", lambda: d.ActivateView(front))
    sm = model(a).SketchManager
    flag(a, sm, "CreateCircleByRadius")
    seg = sm.CreateCircleByRadius(centre[0] / 1000, centre[1] / 1000, 0, 0.008)
    arc = _sw_type_info.flagged(seg, "ISketchArc")
    flag(a, arc, "GetRadius", "GetCenterPoint2")
    tryp("  arc radius (m)", lambda: arc.GetRadius())
    tryp("  arc centre", lambda: list(arc.GetCenterPoint2()))
    tryp("CreateDetailViewAt4(2:1)", lambda: d.CreateDetailViewAt4((centre[0] + 130) / 1000, centre[1] / 1000, 0, 0, 2.0, 1.0, "B", 0, True, False, False, 0))
    for name in views(a):
        p("  ", describe(a, name))
    det = views(a)[-1]
    for pt in ([30, 20, 5], [35, 20, 5], [26, 20, 5]):
        tryp(f"  detail model {pt} -> sheet", lambda q=pt: to_sheet(a, det, q))
    p("HOLD 25 s for a screenshot")
    time.sleep(25)


async def case_detaildim(a):
    """Where a hole edge is selectable inside a 2:1 detail view (sheet at 1:1)."""
    import pythoncom
    import win32com.client as w

    null = w.VARIANT(pythoncom.VT_DISPATCH, None)
    _, _, front = await setup(a)
    r = await a.set_sheet_scale(1, 1)
    p("sheet 1:1", r.is_success)
    r = await a.create_detail_view(front, [30, 20, 10], 8, "2:1")
    p("detail", r.is_success, r.data, r.error)
    det = r.data["name"]
    v = view(a, det)
    tryp("  Position", lambda: mm(v.Position))
    tryp("  outline", lambda: mm(v.GetOutline()))
    tryp("  xform", lambda: [round(x, 5) for x in v.ModelToViewTransform.ArrayData])
    tryp("  centre maps to", lambda: to_sheet(a, det, [30, 20, 10]))
    d = drawing(a)
    d.ActivateView(det)
    ext = model(a).Extension
    out = describe(a, det)["outline_mm"]
    cy = (out[1] + out[3]) / 2
    hits = []
    x = out[0]
    while x <= out[2]:
        model(a).ClearSelection2(True)
        if ext.SelectByID2("", "EDGE", x / 1000, cy / 1000, 0, False, 0, null, 0):
            hits.append(round(x, 1))
        x += 0.5
    p("  edge hits along y =", round(cy, 2), hits)
    hits = []
    cx = (out[0] + out[2]) / 2
    y = out[1]
    while y <= out[3]:
        model(a).ClearSelection2(True)
        if ext.SelectByID2("", "EDGE", cx / 1000, y / 1000, 0, False, 0, null, 0):
            hits.append(round(y, 1))
        y += 0.5
    p("  edge hits along x =", round(cx, 2), hits)
    own = to_sheet(a, det, [30, 20, 10])
    hits = []
    x = own[0] - 30
    while x <= own[0] + 30:
        model(a).ClearSelection2(True)
        if ext.SelectByID2("", "EDGE", x / 1000, own[1] / 1000, 0, False, 0, null, 0):
            hits.append(round(x, 1))
        x += 0.5
    p("  OWN-space edge hits along y =", own[1], hits)
    hole = to_sheet(a, det, [35, 20, 10])
    model(a).ClearSelection2(True)
    ok = ext.SelectByID2("", "EDGE", hole[0] / 1000, hole[1] / 1000, 0, False, 0, null, 0)
    p("  select own-space hole edge", hole, ok)
    if ok:
        m = model(a)
        dd = tryp("  AddDimension2", lambda: m.AddDimension2((hole[0] + 8) / 1000, (hole[1] + 8) / 1000, 0))
        if dd is not None:
            p("  dim", dim_read(a, dd))


def nearest_edge(a, v, point_mm):
    """The view's visible edge nearest a model point, by IEdge.GetClosestPointOn."""
    import pythoncom
    import win32com.client as w

    null = w.VARIANT(pythoncom.VT_DISPATCH, None)
    flag(a, v, "GetVisibleEntities2", "SelectEntity")
    edges = tryp("    GetVisibleEntities2(null, 1)", lambda: v.GetVisibleEntities2(null, 1))
    if edges is None:
        edges = tryp("    GetVisibleEntities2(None, 1)", lambda: v.GetVisibleEntities2(None, 1))
    best = None
    for e in list(edges or []):
        e = _sw_type_info.flagged(e, "IEdge")
        flag(a, e, "GetClosestPointOn")
        q = a._attempt(lambda e=e: list(e.GetClosestPointOn(*[c / 1000 for c in point_mm])))
        if not q:
            continue
        d = math.dist([c * 1000 for c in q[:3]], point_mm)
        if best is None or d < best[0]:
            best = (round(d, 3), e)
    p("    edges", len(list(edges or [])), "nearest distance mm", None if best is None else best[0])
    return None if best is None else best[1]


async def case_entities(a):
    """Pick edges by model point through GetVisibleEntities2 + SelectEntity, front and detail."""
    _, _, front = await setup(a)
    await a.set_sheet_scale(1, 1)
    r = await a.create_detail_view(front, [30, 20, 10], 8, "2:1")
    det = r.data["name"]
    m = model(a)
    d = drawing(a)
    for name, pts, where in (
        (front, [[0, 20, 10], [60, 20, 10]], "front width"),
        (front, [[35, 20, 10]], "front hole"),
        (det, [[35, 20, 10]], "detail hole"),
    ):
        p("===", where)
        v = view(a, name)
        tryp(f"  ActivateView({name})", lambda n=name: d.ActivateView(n))
        m.ClearSelection2(True)
        for i, pt in enumerate(pts):
            e = nearest_edge(a, v, pt)
            tryp("    SelectEntity", lambda e=e, i=i: v.SelectEntity(e, i > 0))
        p("    selected", selected(a))
        out = describe(a, name)["outline_mm"]
        for label, x, y in (("sheet", out[2] + 5, out[3] + 5), ("own", *(c + 8 for c in to_sheet(a, name, pts[0])))):
            dd = tryp(f"    AddDimension2 at {label} ({x:.1f}, {y:.1f})", lambda x=x, y=y: m.AddDimension2(x / 1000, y / 1000, 0))
            if dd is not None:
                p("    dim", dim_read(a, dd))
                break


async def case_sheet3(a):
    """Custom paper sizes: no format, and a custom format file."""
    await setup(a)
    d = drawing(a)
    sheet = d.GetCurrentSheet()
    flag(a, sheet, "GetProperties2", "GetName", "GetTemplateName")
    name = sheet.GetName()
    fmt = "C:/ProgramData/SolidWorks/SOLIDWORKS 2025/lang/english/sheetformat/a3 - landscape.slddrt"
    for size, tmpl, tname, w, h in ((12, 13, "", 0.5, 0.3), (12, 12, fmt, 0.6, 0.35), (8, 12, fmt, 0, 0), (9, 9, "", 0, 0)):
        ok = tryp(f"  SetupSheet5(size {size}, template {tmpl}, {tname[-22:]!r}, {w}x{h})", lambda s_=size, t=tmpl, n=tname, w_=w, h_=h: d.SetupSheet5(name, s_, t, 1.0, 1.0, False, n, w_, h_, "Default", True))
        sheet = d.GetCurrentSheet()
        flag(a, sheet, "GetProperties2", "GetTemplateName")
        tryp("    GetProperties2()", lambda: [round(x, 4) if isinstance(x, float) else x for x in sheet.GetProperties2()])
        tryp("    GetTemplateName", lambda: sheet.GetTemplateName())


async def case_title3(a):
    """Title from the model's Description; annotations listed with their text."""
    from solidworks_mcp.adapters.solidworks.documentation import _read_custom_property

    _, _, front = await setup(a)
    d = drawing(a)
    sh = d.GetCurrentSheet()
    flag(a, sh, "GetName")
    name = a._attempt(lambda: sh.GetName())
    d.SetupSheet5(name, 8, 8, 1.0, 1.0, False, "", 0, 0, "Default", True)
    v = view(a, front)
    ref = a._attempt(lambda: v.ReferencedDocument)
    p("  ReferencedDocument", ref is not None)
    ref = _sw_type_info.flagged(ref, "IModelDoc2")
    flag(a, ref, "GetTitle")
    p("  ref title", a._attempt(lambda: ref.GetTitle()))
    cpm = _sw_type_info.flagged(ref.Extension.CustomPropertyManager(""), "ICustomPropertyManager")
    tryp("  model Add3 Description", lambda: cpm.Add3("Description", 30, "Plate", 2))
    p("  model read back", _read_custom_property(a, cpm, "Description"))
    dcpm = _sw_type_info.flagged(model(a).Extension.CustomPropertyManager(""), "ICustomPropertyManager")
    tryp("  drawing Add3 DrawnBy", lambda: dcpm.Add3("DrawnBy", 30, "MS", 2))
    p("  drawing read back", _read_custom_property(a, dcpm, "DrawnBy"))
    model(a).EditRebuild3()
    notes(a, d, "after")
    await a.add_note({"text": "BREAK SHARP EDGES", "position_x": 50, "position_y": 40})
    await a.add_dimension(front, "diameter", [[35, 20, 10]])
    await a.auto_center_marks(front)
    vv = _sw_type_info.flagged(d.GetFirstView(), "IView")
    while vv is not None:
        flag(a, vv, "GetName2", "GetFirstAnnotation3", "GetNextView", "GetAnnotationCount", "GetTableAnnotationCount")
        p("view", a._attempt(lambda: vv.GetName2()), "annotations", a._attempt(lambda: vv.GetAnnotationCount()), "tables", a._attempt(lambda: vv.GetTableAnnotationCount()))
        ann = a._attempt(lambda: vv.GetFirstAnnotation3())
        while ann is not None:
            an = _sw_type_info.flagged(ann, "IAnnotation")
            flag(a, an, "GetType", "GetName", "GetNext3", "GetSpecificAnnotation", "GetPosition", "IsDangling")
            kind = a._attempt(lambda: an.GetType())
            spec = a._attempt(lambda: an.GetSpecificAnnotation())
            text = None
            if kind == 6 and spec is not None:
                nn = _sw_type_info.flagged(spec, "INote")
                flag(a, nn, "GetText")
                text = a._attempt(lambda: nn.GetText())
            p("   ann", kind, a._attempt(lambda: an.GetName()), repr(text), "owner", a._attempt(lambda: an.OwnerType), "dangling", a._attempt(lambda: an.IsDangling()))
            ann = a._attempt(lambda: an.GetNext3())
        vv = a._attempt(lambda: vv.GetNextView())
        if vv is not None:
            vv = _sw_type_info.flagged(vv, "IView")


async def case_projected2(a):
    import pythoncom
    import win32com.client as w

    null = w.VARIANT(pythoncom.VT_DISPATCH, None)
    _, _, front = await setup(a)
    d = drawing(a)
    pos = describe(a, front)["position_mm"]
    ext = model(a).Extension
    for label, dx, dy in (("right", 110, 0), ("above", 0, 90), ("left", -110, 0), ("below", 0, -90)):
        tryp(f"ActivateView({front})", lambda: d.ActivateView(front))
        tryp("  select parent", lambda: ext.SelectByID2(front, "DRAWINGVIEW", 0, 0, 0, False, 0, null, 0))
        v = tryp(f"CreateUnfoldedViewAt3 {label}", lambda x=dx, y=dy: d.CreateUnfoldedViewAt3((pos[0] + x) / 1000, (pos[1] + y) / 1000, 0, False))
    for name in views(a):
        desc = describe(a, name)
        p("  ", desc)
    for name in views(a):
        for pt in ([0, 0, 0], [60, 40, 10]):
            tryp(f"  {name} model {pt} -> sheet", lambda n=name, q=pt: to_sheet(a, n, q))
        tryp(f"  {name} transform", lambda n=name: [round(x, 4) for x in view(a, n).ModelToViewTransform.ArrayData])


async def case_projected(a):
    _, _, front = await setup(a)
    d = drawing(a)
    pos = describe(a, front)["position_mm"]
    tryp(f"ActivateView({front})", lambda: d.ActivateView(front))
    ext = model(a).Extension
    tryp("  select front view", lambda: ext.SelectByID2(front, "DRAWINGVIEW", 0, 0, 0, False, 0, None, 0))
    v = tryp("CreateUnfoldedViewAt3 right (+110)", lambda: d.CreateUnfoldedViewAt3((pos[0] + 110) / 1000, pos[1] / 1000, 0, False))
    p("  returned", type(v).__name__ if v is not None else None)
    tryp("  select front view again", lambda: ext.SelectByID2(front, "DRAWINGVIEW", 0, 0, 0, False, 0, None, 0))
    v = tryp("CreateUnfoldedViewAt3 above (+90)", lambda: d.CreateUnfoldedViewAt3(pos[0] / 1000, (pos[1] + 90) / 1000, 0, False))
    model(a).ClearSelection2(True)
    v = tryp("CreateUnfoldedViewAt3 below, nothing selected", lambda: d.CreateUnfoldedViewAt3(pos[0] / 1000, (pos[1] - 90) / 1000, 0, False))
    p("views", views(a))
    for name in views(a):
        p("  ", describe(a, name))


def select_at(a, kind, sheet_mm, append=False, mark=0):
    import pythoncom
    import win32com.client as w

    ext = model(a).Extension
    null = w.VARIANT(pythoncom.VT_DISPATCH, None)
    return tryp(
        f"  SelectByID2 {kind} at sheet {sheet_mm} append {append}",
        lambda: ext.SelectByID2("", kind, sheet_mm[0] / 1000, sheet_mm[1] / 1000, 0, append, mark, null, 0),
    )


def selected(a):
    m = model(a)
    sm = m.SelectionManager
    flag(a, sm, "GetSelectedObjectCount2", "GetSelectedObjectType3", "GetSelectedObject6")
    n = a._attempt(lambda: sm.GetSelectedObjectCount2(-1), default=0)
    return [a._attempt(lambda i=i: sm.GetSelectedObjectType3(i, -1)) for i in range(1, (n or 0) + 1)]


def dim_read(a, dd):
    if dd is None:
        return None
    dd = _sw_type_info.flagged(dd, "IDisplayDimension")
    flag(a, dd, "GetDimension2", "GetText", "GetType")
    dim = _sw_type_info.flagged(dd.GetDimension2(0), "IDimension")
    flag(a, dim, "GetSystemValue3", "GetValue3", "GetNameForSelection")
    return {
        "type": a._attempt(lambda: dd.Type2),
        "system_value": a._attempt(lambda: dim.SystemValue),
        "value": a._attempt(lambda: dim.Value),
        "full_name": a._attempt(lambda: dim.FullName),
        "driven": a._attempt(lambda: dim.DrivenState),
        "text0": a._attempt(lambda: dd.GetText(0)),
        "text1": a._attempt(lambda: dd.GetText(1)),
    }


async def case_dims(a):
    _, _, front = await setup(a)
    left = to_sheet(a, front, [0, 20, 10])
    right = to_sheet(a, front, [60, 20, 10])
    top = to_sheet(a, front, [30, 40, 10])
    bottom = to_sheet(a, front, [30, 0, 10])
    hole = to_sheet(a, front, [35, 20, 10])
    p("sheet points", {"left": left, "right": right, "top": top, "bottom": bottom, "hole": hole})
    d = drawing(a)
    m = model(a)
    ext = m.Extension
    flag(a, ext, "AddDimension")
    tryp(f"ActivateView({front})", lambda: d.ActivateView(front))
    m.ClearSelection2(True)
    select_at(a, "EDGE", left)
    select_at(a, "EDGE", right, append=True)
    p("  selected types", selected(a))
    dd = tryp("  AddDimension2(above)", lambda: m.AddDimension2(left[0] / 1000 + 0.03, top[1] / 1000 + 0.01, 0))
    p("  width dim", dim_read(a, dd))
    m.ClearSelection2(True)
    select_at(a, "EDGE", left)
    select_at(a, "EDGE", right, append=True)
    dd = tryp("  Extension.AddDimension(direction 1 horizontal?)", lambda: ext.AddDimension(left[0] / 1000 + 0.03, top[1] / 1000 + 0.02, 0, 1))
    p("  width dim 2", dim_read(a, dd))
    m.ClearSelection2(True)
    select_at(a, "EDGE", top)
    select_at(a, "EDGE", bottom, append=True)
    dd = tryp("  AddDimension2(left, vertical)", lambda: m.AddDimension2(left[0] / 1000 - 0.015, left[1] / 1000, 0))
    p("  height dim", dim_read(a, dd))
    m.ClearSelection2(True)
    select_at(a, "EDGE", hole)
    p("  selected types", selected(a))
    dd = tryp("  AddDimension2(hole)", lambda: m.AddDimension2(hole[0] / 1000 + 0.02, hole[1] / 1000 + 0.02, 0))
    p("  hole dim", dim_read(a, dd))
    m.ClearSelection2(True)
    outside = to_sheet(a, front, [-5, 20, 10])
    select_at(a, "EDGE", outside)
    p("  selected types outside", selected(a))
    m.ClearSelection2(True)
    v = view(a, front)
    tryp("  GetVisibleEntityCount2(edges=1? )", lambda: v.GetVisibleEntityCount2(None, 1))
    dims = tryp("  view GetDisplayDimensions", lambda: v.GetDisplayDimensions())
    for dd in dims or []:
        p("    ", dim_read(a, dd))
    # Auto dimension on the view.
    tryp(f"ActivateView({front})", lambda: d.ActivateView(front))
    tryp("  select view", lambda: ext.SelectByID2(front, "DRAWINGVIEW", 0, 0, 0, False, 0, None, 0))
    tryp("  AutoDimension(1 all,1 baseline,1,1,1)", lambda: d.AutoDimension(1, 1, 1, 1, 1))
    dims = a._attempt(lambda: view(a, front).GetDisplayDimensions(), default=None)
    p("  dims after AutoDimension", len(dims or []))
    for dd in dims or []:
        p("    ", dim_read(a, dd))


async def case_callout(a):
    for wizard in (False, True):
        p("=== wizard" if wizard else "=== plain cut")
        _, _, front = await setup(a, wizard=wizard)
        d = drawing(a)
        m = model(a)
        hole = to_sheet(a, front, [35, 20, 10])
        tryp(f"ActivateView({front})", lambda: d.ActivateView(front))
        m.ClearSelection2(True)
        select_at(a, "EDGE", hole)
        p("  selected types", selected(a))
        c = tryp("  AddHoleCallout2", lambda: d.AddHoleCallout2(hole[0] / 1000 + 0.02, hole[1] / 1000 + 0.02, 0))
        if c is not None:
            c = _sw_type_info.flagged(c, "IDisplayDimension")
            flag(a, c, "GetText")
            for i in range(0, 6):
                tryp(f"    GetText({i})", lambda i=i: c.GetText(i))
            tryp("    Type2", lambda: c.Type2)
        title = a._attempt(lambda: a._get_attr_or_call(a.currentModel, "GetTitle"))
        a._attempt(lambda: a.swApp.CloseDoc(title))
        if not wizard:
            a._attempt(lambda: a.swApp.CloseDoc("probe_plate.SLDPRT"))


async def case_sheet(a):
    await setup(a)
    d = drawing(a)
    sheet = d.GetCurrentSheet()
    flag(a, sheet, "GetProperties2", "GetName", "GetTemplateName", "GetSize")
    p("before", tryp("  GetProperties2", lambda: list(sheet.GetProperties2)))
    tryp("  GetTemplateName", lambda: sheet.GetTemplateName())
    name = a._attempt(lambda: sheet.GetName())
    # swDwgPaperSizes_e: A3 = 8 (A4=6? check), swDwgTemplateNone=? custom=12
    for size, tmpl in ((8, 12), (8, 0)):
        tryp(f"  SetupSheet5({name}, size {size}, template {tmpl}, 1:2, first)", lambda s=size, t=tmpl: d.SetupSheet5(name, s, t, 1.0, 2.0, True, "", 0.0, 0.0, "Default", True))
        sheet = d.GetCurrentSheet()
        flag(a, sheet, "GetProperties2", "GetTemplateName")
        p("    after", tryp("    GetProperties2", lambda: list(sheet.GetProperties2)))
        tryp("    GetTemplateName", lambda: sheet.GetTemplateName())
    p("views", [describe(a, n) for n in views(a)])


def notes(a, d, label):
    sheet_view = _sw_type_info.flagged(d.GetFirstView(), "IView")
    flag(a, sheet_view, "GetFirstNote")
    note = a._attempt(lambda: sheet_view.GetFirstNote())
    n_count = 0
    while note is not None:
        n = _sw_type_info.flagged(note, "INote")
        flag(a, n, "GetText", "GetNext")
        linked = a._attempt(lambda: n.PropertyLinkedText)
        text = a._attempt(lambda: n.GetText())
        if linked and "$PRP" in str(linked):
            p(f"  {label} note", repr(text), "| linked:", repr(linked))
        n_count += 1
        note = a._attempt(lambda: n.GetNext())
    p(f"  {label} notes on the sheet view: {n_count}")


async def case_sheet2(a):
    await setup(a)
    d = drawing(a)
    sheet = d.GetCurrentSheet()
    flag(a, sheet, "GetProperties2", "GetName", "GetTemplateName")
    name = a._attempt(lambda: sheet.GetName())
    tryp("  before GetProperties2()", lambda: list(sheet.GetProperties2()))
    for size, tmpl, first in ((8, 8, True), (6, 6, False), (12, 12, False)):
        ok = tryp(f"  SetupSheet5(size {size}, template {tmpl}, first {first})", lambda s=size, t=tmpl, f=first: d.SetupSheet5(name, s, t, 1.0, 2.0, f, "", 0.5, 0.3, "Default", True))
        sheet = d.GetCurrentSheet()
        flag(a, sheet, "GetProperties2", "GetTemplateName")
        tryp("    GetProperties2()", lambda: [round(x, 4) if isinstance(x, float) else x for x in sheet.GetProperties2()])
        tryp("    GetTemplateName", lambda: sheet.GetTemplateName())
        if size == 8:
            notes(a, d, "A3")
            m = model(a)
            cpm = m.Extension.CustomPropertyManager("")
            flag(a, cpm, "Add3", "Get6", "GetNames")
            for key, value in (("Title", "Plate"), ("DrawnBy", "MS"), ("Description", "Plate desc"), ("DwgNo", "D-001"), ("Revision", "B")):
                tryp(f"  Add3 {key}", lambda k=key, v=value: cpm.Add3(k, 30, v, 2))
            m.EditRebuild3()
            notes(a, d, "after props")
            pm = a.swApp.GetDocuments()
            tryp("  part props on model", lambda: None)


async def case_title(a):
    await setup(a)
    d = drawing(a)
    sheet_view = _sw_type_info.flagged(d.GetFirstView(), "IView")
    flag(a, sheet_view, "GetFirstNote")
    note = a._attempt(lambda: sheet_view.GetFirstNote())
    while note is not None:
        n = _sw_type_info.flagged(note, "INote")
        flag(a, n, "GetText", "PropertyLinkedText", "GetNext")
        p("  note", repr(a._attempt(lambda: n.GetText())), "| linked:", repr(a._attempt(lambda: n.PropertyLinkedText)))
        note = a._attempt(lambda: n.GetNext())
    m = model(a)
    cpm = m.Extension.CustomPropertyManager("")
    flag(a, cpm, "Add3", "Get6", "GetNames")
    p("  drawing properties", tryp("  GetNames", lambda: cpm.GetNames()))
    for key, value in (("Title", "Plate"), ("DrawnBy", "MS"), ("Description", "Plate desc"), ("DwgNo", "D-001")):
        tryp(f"  Add3 {key}", lambda k=key, v=value: cpm.Add3(k, 30, v, 2))
    m.EditRebuild3()
    p("  drawing properties after", tryp("  GetNames", lambda: cpm.GetNames()))
    note = a._attempt(lambda: sheet_view.GetFirstNote())
    while note is not None:
        n = _sw_type_info.flagged(note, "INote")
        flag(a, n, "GetText", "PropertyLinkedText", "GetNext")
        p("  note after", repr(a._attempt(lambda: n.GetText())), "| linked:", repr(a._attempt(lambda: n.PropertyLinkedText)))
        note = a._attempt(lambda: n.GetNext())


async def case_inspect(a):
    path, _, front = await setup(a)
    r = await a.insert_model_dimensions({})
    p("insert_model_dimensions", r.is_success, r.data, r.error)
    d = drawing(a)
    v = _sw_type_info.flagged(d.GetFirstView(), "IView")
    while v is not None:
        flag(a, v, "GetName2", "GetDisplayDimensions", "GetFirstAnnotation3", "GetNextView", "GetAnnotationCount")
        name = a._attempt(lambda: v.GetName2())
        p("view", name, "type", a._attempt(lambda: v.Type), "annotations", a._attempt(lambda: v.GetAnnotationCount()))
        ann = a._attempt(lambda: v.GetFirstAnnotation3())
        while ann is not None:
            an = _sw_type_info.flagged(ann, "IAnnotation")
            flag(a, an, "GetType", "GetName", "GetNext3", "GetPosition")
            p("   ann", a._attempt(lambda: an.GetType()), a._attempt(lambda: an.GetName()), mm(a._attempt(lambda: an.GetPosition())))
            ann = a._attempt(lambda: an.GetNext3())
        for dd in a._attempt(lambda: v.GetDisplayDimensions(), default=None) or []:
            p("   dim", dim_read(a, dd))
        v = a._attempt(lambda: v.GetNextView())
        if v is not None:
            v = _sw_type_info.flagged(v, "IView")


async def main(case):
    a = PyWin32Adapter({})
    await a.connect()
    before = set(open_titles(a))
    p("already open (left alone)", sorted(before))
    try:
        await globals()[f"case_{case}"](a)
    finally:
        # Close only the documents the probe opened, without saving.
        for title in open_titles(a):
            if title not in before:
                p("close", title, a._attempt(lambda t=title: a.swApp.CloseDoc(t), default="X"))
        await a.disconnect()


def open_titles(a):
    docs = a._attempt(lambda: a.swApp.GetDocuments(), default=None) or []
    titles = []
    for doc in docs:
        doc = _sw_type_info.flagged(doc, "IModelDoc2")
        flag(a, doc, "GetTitle")
        title = a._attempt(lambda d=doc: d.GetTitle())
        if title:
            titles.append(str(title))
    return titles


if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in CASES:
        sys.exit(f"usage: probe_drawing_details.py {{{'|'.join(CASES)}}}")
    asyncio.run(main(sys.argv[1]))
