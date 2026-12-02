r"""Probe: beam studies against beam theory (add-beam-simulation, task 1.1).

Builds a 1000 mm cantilever along +X from an ANSI inch pipe with the server's
own weldment tools, in Plain Carbon Steel, then, in process through
``PyWin32Adapter._sim`` (separate COM clients hung in the 2026-11-11 spikes):

- ``members``: no selection at all. Reads ``CWBeamBody.BeamBodyName`` and
  ``GetBeamBodyByName``, then tries AddRestraint on the beam's end vertex,
  end edge and the 3D sketch end point. (A SIMELEMENT SelectByID2 pick hung
  SOLIDWORKS in process on 2026-11-14 and is never used. ICWJoints, per the
  type library, has no call that lists joints.)
- load cases take ``--joint=vertex|edge|sketchpoint`` for the fixture and the
  tip load;
- one study per load case (never DeleteStudy: it hangs with fixtures):
  tip  : 1000 N at the tip joint along Top Plane's normal (-Y)
  tipz : 1000 N at the tip joint along Front Plane's normal (-Z)
  axial: 1000 N at the tip joint along Right Plane's normal (+X)
  pl   : -2000 on the beam, per_length flag set
  plmm : -2.0 on the beam, per_length flag set (N/mm?)
  plu1 : -2000, per_length, then ForceBeginEdit Unit = 1
  plnu : -2000, per_length, non-uniform flags set
  tot  : -2000 on the beam, per_length off
  grav : gravity only, 9.81 down Y
  each reporting the summed reaction, UY/UZ/UX extremes and the four
  GetBeamMinMaxStress components, next to the hand values.

The part is closed without saving at the end.

    $env:PYTHONPATH = "src"
    .venv\Scripts\python.exe -u spikes\simulation\probe_beam_benchmarks.py [case ...]
"""

from __future__ import annotations

import asyncio
import math
import sys
import time

from fastmcp import FastMCP

from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter
from solidworks_mcp.adapters.solidworks import simulation as S
from solidworks_mcp.tools.weldments import register_weldment_tools

L_MM = 1000.0
E_MPA = 210000.0  # Plain Carbon Steel
CASES = ("tip", "tipz", "axial", "pl", "plmm", "plu1", "plnu", "tot", "grav")


def p(*a):
    print(*a, flush=True)


def radii(node, out):
    if isinstance(node, dict):
        for k, v in node.items():
            if k == "radius_mm" and isinstance(v, (int, float)):
                out.add(round(float(v), 4))
            else:
                radii(v, out)
    elif isinstance(node, list):
        for v in node:
            radii(v, out)
    return out


class Frame:
    """The cantilever's section, from its faces and volume."""

    def __init__(self, ro, ri, volume_mm3, mass_kg):
        self.ro, self.ri = ro, ri
        self.area = volume_mm3 / L_MM
        self.area_circle = math.pi * (ro**2 - ri**2)
        self.inertia = math.pi * ((2 * ro) ** 4 - (2 * ri) ** 4) / 64
        self.mass = mass_kg

    def hand(self, case):
        ei = E_MPA * self.inertia
        if case in ("tip", "tipz"):
            return {"defl_mm": 1000 * L_MM**3 / (3 * ei), "stress_mpa": 1000 * L_MM * self.ro / self.inertia, "reaction_n": 1000}
        if case == "axial":
            return {"defl_mm": 1000 * L_MM / (E_MPA * self.area), "stress_mpa": 1000 / self.area, "reaction_n": 1000}
        if case in ("pl", "plmm", "plu1", "plnu", "tot"):
            w = 2.0  # N/mm
            return {"defl_mm": w * L_MM**4 / (8 * ei), "stress_mpa": w * L_MM**2 / 2 * self.ro / self.inertia, "reaction_n": 2000}
        if case == "grav":
            return {"reaction_n": self.mass * 9.81}
        return {}


def run_case(sess, case, planes, beam_body, tip_joint, root_joint):
    v = S._variant
    mgr = sess.manager()
    name = f"Probe {case}"
    err = S._out_int()
    st = sess.flag(mgr.CreateNewStudy3(name, 0, 0, err), "RunAnalysis", "CreateMesh")
    mgr.ActiveStudy = int(mgr.StudyCount) - 1
    comp = sess.flag(sess.flag(st.SolidManager, "GetComponentAt").GetComponentAt(0, S._out_int()), "GetSolidBodyAt")
    sb = sess.flag(comp.GetSolidBodyAt(0, S._out_int()), "ConvertToBeamBody")
    conv = sb.ConvertToBeamBody()
    bm = sess.flag(st.BeamManager, "GetBeamBodyAt", "GetJointGroup")
    joints = sess.flag(bm.GetJointGroup(S._out_int()), "JointsBeginEdit", "JointsEndEdit", "CalculateJoints")
    joints.JointsBeginEdit()
    joints.IncludeAllSelectedBeam = True
    joints.CalculateJoints()
    je = joints.JointsEndEdit()
    lbc = sess.flag(st.LoadsAndRestraintsManager, "AddRestraint", "AddForce3", "AddGravity")
    roots, tips = end_entities(sess, beam_body, root_joint[0]), end_entities(sess, beam_body, tip_joint[0])
    p(f"[{case}] route {ROUTE}: {len(roots)} root / {len(tips)} tip entities")
    root = roots[0] if roots else None
    tip = tips[0] if tips else None
    e = S._out_int()
    fix = lbc.AddRestraint(0, v("entities", [root]), v("dispatch", None), e) if root is not None else None
    p(f"[{case}] study {S._code(err)} convert {conv} beams {bm.BeamCount} joints {je} fix {fix is not None} err {S._code(e)}")

    def force(sel_type, ents, plane, value, per_len=False, nu=False):
        e = S._out_int()
        f = lbc.AddForce3(
            0, sel_type, 2, 0, 0, 0, v("doubles", []), v("doubles", []), nu, nu, 0, 0, 4, 0.0,
            v("doubles", [0.0, 0.0, value, 0.0, 0.0, 0.0]), False, False, v("entities", ents),
            v("dispatch", plane), per_len, e,
        )
        p(f"[{case}] force sel {sel_type} value {value} per_len {per_len} nu {nu} -> {f is not None} err {S._code(e)}")
        return f

    if case == "tip":
        force(1, [tip], planes["Top Plane"], -1000.0)
    elif case == "tipz":
        force(1, [tip], planes["Front Plane"], -1000.0)
    elif case == "axial":
        force(1, [tip], planes["Right Plane"], 1000.0)
    elif case == "pl":
        force(2, [beam_body], planes["Top Plane"], -2000.0, per_len=True)
    elif case == "plmm":
        force(2, [beam_body], planes["Top Plane"], -2.0, per_len=True)
    elif case == "plu1":
        f = force(2, [beam_body], planes["Top Plane"], -2000.0, per_len=True)
        if f is not None:
            sess.flag(f, "ForceBeginEdit", "ForceEndEdit")
            p(f"[{case}] unit before {sess._try(lambda: f.Unit)}")
            f.ForceBeginEdit()
            f.Unit = 1
            p(f"[{case}] end edit {f.ForceEndEdit()} unit after {sess._try(lambda: f.Unit)}")
    elif case == "plnu":
        force(2, [beam_body], planes["Top Plane"], -2000.0, per_len=True, nu=True)
    elif case == "tot":
        force(2, [beam_body], planes["Top Plane"], -2000.0)
    elif case == "grav":
        e = S._out_int()
        g = sess.flag(lbc.AddGravity(v("dispatch", planes["Top Plane"]), e), "GravityBeginEdit", "GravityEndEdit",
                      "SetGravitationalAcclerationValues", "GetGravitationalAcclerationValues")
        g.GravityBeginEdit()
        g.Unit = 0
        g.SetGravitationalAcclerationValues(0.0, 0.0, -9.81)
        p(f"[{case}] gravity err {S._code(e)} end {g.GravityEndEdit()} rev {sess._try(lambda: g.ReverseDirectionNormalToPlane2)}")
    t0 = time.time()
    m = S._mesh(sess, st, "high", None)
    code = st.RunAnalysis()
    p(f"[{case}] mesh {m} type {st.Mesh.MeshType} run {code} in {time.time() - t0:.1f}s")
    st = sess.study(name)
    res = sess.flag(st.Results, "GetMinMaxDisplacement", "GetReactionForcesAndMoments", "GetBeamMinMaxStress")
    null = v("dispatch", None)
    disp = {n: sess._try(lambda c=c: res.GetMinMaxDisplacement(c, 1, null, 0, S._out_int())) for c, n in ((0, "ux"), (1, "uy"), (2, "uz"), (3, "ures"))}
    rf = res.GetReactionForcesAndMoments(0, null, 0, S._out_int())
    stress = {c: sess._try(lambda c=c: res.GetBeamMinMaxStress(c, 1, 3, S._out_int())) for c in range(6)}
    return {"disp": disp, "reaction": S.reaction_totals(rf), "beam_stress": stress}


STAGES: set = set()
ROUTE = "vertex"  # set from --joint=<route>; never a SIMELEMENT selection (it hung SOLIDWORKS 2026-11-14)


def end_entities(sess, body, x_mm):
    """Entities at the beam end x = x_mm, found without any selection.

    vertex      : the body's vertices at that end
    edge        : the body's edges whose every vertex/closest point is at that end
    sketchpoint : the 3D sketch line's end point
    """
    tol = 1e-4
    x = x_mm / 1000
    if ROUTE == "sketchpoint":
        model = sess.flag(sess._adapter.currentModel, "FeatureByName")
        sk = sess.flag(sess.flag(model.FeatureByName("3DSketch1"), "GetSpecificFeature2").GetSpecificFeature2(), "GetSketchSegments")
        seg = sess.flag(sk.GetSketchSegments()[0], "GetStartPoint2", "GetEndPoint2")
        out = []
        for pt in (seg.GetStartPoint2(), seg.GetEndPoint2()):
            if abs(float(pt.X) - x) < tol:
                out.append(pt)
        return out
    b = sess.flag(body, "GetVertices", "GetEdges")
    if ROUTE == "vertex":
        out = []
        for vx in b.GetVertices() or ():
            pt = sess.flag(vx, "GetPoint").GetPoint()
            if abs(pt[0] - x) < tol:
                out.append(vx)
        return out
    out = []
    for ed in b.GetEdges() or ():
        ed = sess.flag(ed, "GetCurve", "GetCurveParams2")
        prm = ed.GetCurveParams2()  # start xyz, end xyz, ...
        if abs(prm[0] - x) < tol and abs(prm[3] - x) < tol:
            out.append(ed)
    return out


def joint_entities(sess, st, lbc, body):
    """No selection: which entities AddRestraint accepts on a beam study."""
    v = S._variant
    bm = sess.flag(st.BeamManager, "GetBeamBodyAt", "GetBeamBodyByName", "GetJointGroup")
    b = bm.GetBeamBodyAt(0, S._out_int())
    name = sess._try(lambda: b.BeamBodyName, "X")
    by_name = sess._try(lambda: bm.GetBeamBodyByName(name, S._out_int()), "X") if isinstance(name, str) else None
    p(f"beam name {name!r} by-name found {by_name is not None and by_name != 'X'} type {sess._try(lambda: b.BeamType, 'X')}")
    global ROUTE
    keep = ROUTE
    for route in ("vertex", "edge", "sketchpoint"):
        ROUTE = route
        ents = sess._try(lambda: end_entities(sess, body, 0.0), "X")
        n = len(ents) if isinstance(ents, list) else ents
        if not ents or ents == "X":
            p(f"route {route}: {n} entities at x=0")
            continue
        e = S._out_int()
        fix = sess._try(lambda: lbc.AddRestraint(0, v("entities", ents[:1]), v("dispatch", None), e), "X")
        p(f"route {route}: {n} entities at x=0, AddRestraint -> {fix is not None and fix != 'X'} err {S._code(e)}")
    ROUTE = keep


def introspect(sess, beam_body):
    """One study, no selection: beam naming and the joint-entity routes."""
    mgr = sess.manager()
    st = sess.flag(mgr.CreateNewStudy3("Probe joints", 0, 0, S._out_int()), "RunAnalysis", "CreateMesh")
    mgr.ActiveStudy = int(mgr.StudyCount) - 1
    comp = sess.flag(sess.flag(st.SolidManager, "GetComponentAt").GetComponentAt(0, S._out_int()), "GetSolidBodyAt")
    sb = sess.flag(comp.GetSolidBodyAt(0, S._out_int()), "ConvertToBeamBody")
    p("solid body", sb.SolidBodyName, "convert", sb.ConvertToBeamBody())
    bm = sess.flag(st.BeamManager, "GetJointGroup")
    jg = sess.flag(bm.GetJointGroup(S._out_int()), "JointsBeginEdit", "JointsEndEdit", "CalculateJoints")
    jg.JointsBeginEdit()
    jg.IncludeAllSelectedBeam = True
    jg.CalculateJoints()
    p("joints end", jg.JointsEndEdit())
    lbc = sess.flag(st.LoadsAndRestraintsManager, "AddRestraint")
    if "pick" in STAGES:
        guarded_pick(sess, lbc)
    else:
        joint_entities(sess, st, lbc, beam_body)
    model = sess.flag(sess._adapter.currentModel, "GetTitle")
    p("alive", sess._try(lambda: model.GetTitle(), "DEAD"))


def guarded_pick(sess, lbc):
    """ONE SIMELEMENT pick at the beam start, after a redraw and a settle."""
    v = S._variant
    model = sess.flag(sess._adapter.currentModel, "ClearSelection2", "GraphicsRedraw2", "ViewZoomtofit2", "GetTitle")
    ext = sess.flag(model.Extension, "SelectByID2")
    selmgr = sess.flag(model.SelectionManager, "GetSelectedObject6", "GetSelectedObjectType3", "GetSelectedObjectCount2")
    model.ViewZoomtofit2()
    model.GraphicsRedraw2()
    time.sleep(2.0)
    p("before pick, alive", sess._try(lambda: model.GetTitle(), "DEAD"))
    model.ClearSelection2(True)
    t0 = time.time()
    p("picking SIMELEMENT at (0, 0, 0) ...")
    ok = ext.SelectByID2("", "SIMELEMENT", 0.0, 0.0, 0.0, False, 0, v("dispatch", None), 0)
    p(f"pick returned {ok} in {time.time() - t0:.2f}s")
    n = selmgr.GetSelectedObjectCount2(-1)
    obj = selmgr.GetSelectedObject6(1, -1) if n else None
    typ = selmgr.GetSelectedObjectType3(1, -1) if n else None
    model.ClearSelection2(True)
    p(f"selected {n} type {typ} object {obj is not None}")
    if obj is not None:
        e = S._out_int()
        fix = lbc.AddRestraint(0, v("entities", [obj]), v("dispatch", None), e)
        p(f"AddRestraint on the joint -> {fix is not None} err {S._code(e)}")


async def build_blocks(a):
    """A 100 x 100 x 10 plate behind x = 0 and a 60 x 60 x 10 block past x = 1000, own bodies."""
    from solidworks_mcp.adapters.base import ExtrusionParameters

    assert (await a.create_sketch("Right Plane")).is_success
    assert (await a.add_rectangle(-50, -50, 50, 50)).is_success
    assert (await a.exit_sketch()).is_success
    r = await a.create_extrusion(ExtrusionParameters(depth=10, reverse_direction=True, merge_result=False))
    p("plate", r.status, r.error)
    pl = await a.create_reference_plane("Right Plane", offset=L_MM)
    p("tip plane", pl.status, pl.error, (pl.data or {}).get("name"))
    assert (await a.create_sketch(pl.data["name"])).is_success
    assert (await a.add_rectangle(-30, -30, 30, 30)).is_success
    assert (await a.exit_sketch()).is_success
    r = await a.create_extrusion(ExtrusionParameters(depth=10, merge_result=False))
    p("tip block", r.status, r.error)
    m = await a.get_mass_properties()
    p("bodies volume mm3", m.data.volume if m.is_success else m.error)


JOINTS = "none"  # --joints=none|calc|treat, solid cases only
SOLID_HAND_P = 1000.0  # N on the tip block
SOLID_W = 2.0  # N/mm along the beam


GRAV = (0.0, -9.81, 0.0)
CONVERT = False


def beam_reads(a, name, beam_load=None, gravity=False):
    """In process: optional beam load or gravity, then nothing else (no selection)."""
    v = S._variant

    def fn(sess):
        st = sess.study(name)
        bm = sess.flag(st.BeamManager, "GetBeamBodyAt")
        lbc = sess.flag(st.LoadsAndRestraintsManager, "AddForce3", "AddGravity")
        model = sess.flag(a.currentModel, "FeatureByName")
        top = model.FeatureByName("Top Plane")
        out = {"beams": int(bm.BeamCount)}
        if JOINTS != "none":
            # --joints=calc: recalculate joints; --joints=treat: also treat near-touching ends as joints
            jg = sess.flag(sess.flag(st.BeamManager, "GetJointGroup").GetJointGroup(S._out_int()),
                           "JointsBeginEdit", "JointsEndEdit", "CalculateJoints")
            jg.JointsBeginEdit()
            jg.IncludeAllSelectedBeam = True
            if JOINTS == "treat":
                out["treat_set"] = sess._try(lambda: setattr(jg, "IncludeTreatAsJointForClearanceLessThan", True) or True, "X")
            out["calc"] = sess._try(lambda: jg.CalculateJoints(), "X")
            out["joints_end"] = jg.JointsEndEdit()
        if beam_load is not None:
            value, per_len, nu, scale = beam_load
            face = sess.resolve_faces([[L_MM / 2, 24.13, 0.0]])[0][0]
            body = sess.flag(face, "GetBody").GetBody()
            e = S._out_int()
            f = lbc.AddForce3(
                0, 2, 2, 0, 0, 0, v("doubles", []), v("doubles", []), nu, nu, 0, 0, 4, 0.0,
                v("doubles", [0.0, 0.0, value * scale, 0.0, 0.0, 0.0]), False, False, v("entities", [body]),
                v("dispatch", top), per_len, e,
            )
            out["force"] = (f is not None, S._code(e))
        if CONVERT:
            sm = sess.flag(st.SolidManager, "GetComponentAt")
            comp = sess.flag(sm.GetComponentAt(0, S._out_int()), "GetSolidBodyAt")
            b0 = sess.flag(bm.GetBeamBodyAt(0, S._out_int()), "ConvertToSolidBody")
            out["to_solid"] = sess._try(lambda: b0.ConvertToSolidBody(), "X")
            out["after_to_solid"] = {"beams": int(bm.BeamCount), "solids": int(comp.SolidBodyCount)}
            names = []
            for k in range(int(comp.SolidBodyCount)):
                sb = sess.flag(comp.GetSolidBodyAt(k, S._out_int()), "ConvertToBeamBody")
                names.append(str(sb.SolidBodyName))
            out["solid_names"] = names
            for k in range(int(comp.SolidBodyCount)):
                sb = sess.flag(comp.GetSolidBodyAt(k, S._out_int()), "ConvertToBeamBody")
                if "pipe" in str(sb.SolidBodyName).lower():
                    out["to_beam"] = sess._try(lambda: sb.ConvertToBeamBody(), "X")
                    break
            out["after_to_beam"] = {"beams": int(bm.BeamCount), "solids": int(comp.SolidBodyCount)}
        if gravity:
            e = S._out_int()
            g = sess.flag(lbc.AddGravity(v("dispatch", top), e), "GravityBeginEdit", "GravityEndEdit", "SetGravitationalAcclerationValues")
            g.GravityBeginEdit()
            g.Unit = 0
            g.SetGravitationalAcclerationValues(*GRAV)
            out["gravity"] = (S._code(e), g.GravityEndEdit())
        return out

    r = a._sim("probe_beam_setup", fn)
    return r.data if r.is_success else r.error


def beam_results(a, name):
    def fn(sess):
        st = sess.study(name)
        res = sess.flag(st.Results, "GetBeamMinMaxStress", "GetMinMaxDisplacement")
        null = S._variant("dispatch", None)
        return {
            "mesh_type": sess._try(lambda: st.Mesh.MeshType, "X"),
            "uy": sess._try(lambda: res.GetMinMaxDisplacement(1, 1, null, 0, S._out_int()), "X"),
            "beam_stress": {c: sess._try(lambda c=c: res.GetBeamMinMaxStress(c, 1, 3, S._out_int()), "X") for c in range(4)},
        }

    r = a._sim("probe_beam_results", fn)
    return r.data if r.is_success else r.error


async def solid_case(a, case, frame):
    """solid       : plate fixed, 1000 N on the tip block's face
    solid-pl/plmm/plnu/tot : plate fixed, 2000 N/m-ish along the beam (beam load variants)
    solid-grav  : plate fixed, gravity only"""
    name = f"Probe {case}"
    p(f"[{case}] study", (await a.create_study(name)).status)
    fx = await a.add_fixture([[-10.0, 0.0, 0.0]], "fixed", study=name)
    p(f"[{case}] fixture on plate", fx.status if hasattr(fx, "status") else fx, getattr(fx, "error", None))
    ei = E_MPA * frame.inertia
    hand = {}
    if case == "solid":
        ld = await a.add_load([[L_MM + 10.0, 0.0, 0.0]], "force", SOLID_HAND_P, direction="Top Plane", reverse=True, study=name)
        p(f"[{case}] tip-block load", ld.status, ld.error)
        p(f"[{case}] setup", beam_reads(a, name))
        hand = {"reaction_n": SOLID_HAND_P, "defl_mm": SOLID_HAND_P * L_MM**3 / (3 * ei), "stress_mpa": SOLID_HAND_P * L_MM * frame.ro / frame.inertia}
    elif case == "solid-axial":
        ld = await a.add_load([[L_MM + 10.0, 0.0, 0.0]], "force", SOLID_HAND_P, direction="Right Plane", study=name)
        p(f"[{case}] tip-block load", ld.status, ld.error)
        p(f"[{case}] setup", beam_reads(a, name))
        hand = {"reaction_n": SOLID_HAND_P, "axial_mpa (circle A)": SOLID_HAND_P / frame.area_circle,
                "defl_mm": SOLID_HAND_P * L_MM / (E_MPA * frame.area_circle)}
    elif case == "solid-conv":
        global CONVERT
        CONVERT = True
        ld = await a.add_load([[L_MM + 10.0, 0.0, 0.0]], "force", SOLID_HAND_P, direction="Top Plane", reverse=True, study=name)
        p(f"[{case}] setup", beam_reads(a, name))
        CONVERT = False
        hand = {"reaction_n": SOLID_HAND_P, "defl_mm": SOLID_HAND_P * L_MM**3 / (3 * ei)}
    elif case in ("solid-grav", "solid-gravn"):
        global GRAV
        GRAV = (0.0, 0.0, -9.81) if case == "solid-gravn" else (0.0, -9.81, 0.0)
        p(f"[{case}] setup", beam_reads(a, name, gravity=True))
        hand = {"reaction_n": "mass x 9.81 (mass printed above)"}
    else:
        variant = {"solid-pl": (-2000.0, True, False, 1.0), "solid-plmm": (-2000.0, True, False, 1e-3),
                   "solid-plnu": (-2000.0, True, True, 1.0), "solid-tot": (-2000.0, False, False, 1.0)}[case]
        p(f"[{case}] setup", beam_reads(a, name, beam_load=variant))
        hand = {"reaction_n": SOLID_W * L_MM, "defl_mm": SOLID_W * L_MM**4 / (8 * ei)}
    p(f"[{case}] mesh", (await a.mesh_study(study=name)).status)
    t0 = time.time()
    run = await a.run_study(name)
    p(f"[{case}] run", run.status, run.error, f"{time.time() - t0:.1f}s")
    res = await a.get_study_results(name)
    data = res.data if res.is_success else res.error
    if isinstance(data, dict):
        p(f"[{case}] displacement_mm", data.get("displacement_mm"))
        p(f"[{case}] reaction_force_n", data.get("reaction_force_n"))
        p(f"[{case}] von_mises", data.get("von_mises_mpa"))
    else:
        p(f"[{case}] results", data)
    p(f"[{case}] beam", beam_results(a, name))
    p(f"[{case}] HAND", hand)


async def main(cases):
    a = PyWin32Adapter({})
    await a.connect()
    mcp = FastMCP("p")
    await register_weldment_tools(mcp, a, {})
    t = {tool.name: tool.fn for tool in await mcp.list_tools()}
    opened = False
    try:
        prof = await a.list_weldment_profiles("ansi inch", "pipe")
        sizes = []
        for typ in (prof.data or {}).get("standards", [{}])[0].get("types", []) if prof.is_success else []:
            sizes = typ.get("sizes") or sizes
        p("pipe sizes", sizes, "" if prof.is_success else prof.error)
        size = next((s for s in sizes if s.startswith("1.5")), sizes[0] if sizes else None)
        assert (await a.create_part()).is_success
        opened = True
        assert (await t["create_3d_sketch"]({}))["status"] == "success"
        line = await t["add_3d_line"]({"start_mm": [0, 0, 0], "end_mm": [L_MM, 0, 0]})
        assert line["status"] == "success", line
        assert (await a.exit_sketch()).is_success
        member = await t["add_structural_member"]({"sketch_name": "3DSketch1", "standard": "ansi inch", "profile_type": "pipe", "size": size, "groups": [{"segments": [line["data"]["segment_name"]]}]})
        p("member", member["status"], member.get("message"))
        assert member["status"] == "success", member
        if any(c.startswith("solid") for c in cases):
            await build_blocks(a)
        p("material", (await a.set_material("Plain Carbon Steel")).status)
        faces = await a.list_faces(surface_type=["cylinder"])
        rs = sorted(radii(faces.data, set()))
        mass = await a.get_mass_properties()
        frame = Frame(rs[-1], rs[0], mass.data.volume, mass.data.mass)
        p(f"section ro {frame.ro} ri {frame.ri} A {frame.area:.2f} (circle {frame.area_circle:.2f}) I {frame.inertia:.0f} mass {frame.mass}")
        if "--saved" in sys.argv:
            import os
            import tempfile

            path = os.path.join(tempfile.gettempdir(), "probe_beam_cantilever.SLDPRT")
            if os.path.exists(path):
                os.remove(path)
            p("save", path, (await a.save_file(path)).status)
            p("close", (await a.close_model(save=False)).status)
            opened = False
            reo = await a.open_model(path)
            p("reopen", reo.status, reo.error)
            assert reo.is_success, reo.error
            opened = True

        def probe(sess):
            model = sess.flag(a.currentModel, "FeatureByName", "ForceRebuild3")
            model.ForceRebuild3(False)
            planes = {n: model.FeatureByName(n) for n in ("Top Plane", "Front Plane", "Right Plane")}
            face = sess.resolve_faces([[L_MM / 2, frame.ro, 0.0]])[0][0]
            body = sess.flag(face, "GetBody").GetBody()
            if "members" in cases or "pick" in cases:
                introspect(sess, body)
            for case in [c for c in cases if c in CASES]:
                got = run_case(sess, case, planes, body, (L_MM, 0.0, 0.0), (0.0, 0.0, 0.0))
                p(f"[{case}] RESULT {got}")
                p(f"[{case}] HAND   {frame.hand(case)}")
            return "ok"

        solid_cases = [c for c in cases if c.startswith("solid")]
        if solid_cases:
            for case in solid_cases:
                await solid_case(a, case, frame)
            return
        r = a._sim("probe_beam_benchmarks", probe)
        p("probe", r.status, r.error)
    finally:
        if opened and a.currentModel is not None:
            m = a.currentModel
            from solidworks_mcp.adapters.solidworks import sheet_metal as sm

            sm._flag(a.swApp, "CloseDoc").CloseDoc(str(sm._flag(m, "GetTitle").GetTitle()))
        await a.disconnect()


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    for a in sys.argv[1:]:
        if a.startswith("--joint="):
            ROUTE = a.split("=", 1)[1]
        if a.startswith("--length="):
            L_MM = float(a.split("=", 1)[1])
        if a.startswith("--joints="):
            JOINTS = a.split("=", 1)[1]
    STAGES = set(args)
    asyncio.run(main(args or ["members"]))
