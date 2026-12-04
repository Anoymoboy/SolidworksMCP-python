r"""Probe: simulation setup controls (add-simulation-setup-controls, task 1.1).

One case per process, in process through ``PyWin32Adapter._sim``:

    $env:PYTHONPATH = "src"
    .venv\Scripts\python.exe -u spikes\simulation\probe_setup_controls.py <case>

Parts are built with the adapter's own tools in Plain Carbon Steel
(E 210 GPa, nu 0.28), studied with ``create_study`` / ``add_fixture`` /
``add_load``; the new calls are made raw and printed as SOLIDWORKS returns
them. Parts are closed without saving.

- ``shaft``: a 20 mm shaft, 180 mm long along +x, with a 30 mm, 20 mm
  shoulder on its end; fixed at x = 0; 100 N.m torque (``AddForce3`` type 2)
  on the shoulder's cylinder, RefGeom the face itself, then a reference axis.
  Hand: surface von Mises sqrt(3) 16 T / (pi d^3) = 110.3 MPa; twist at
  x = 180 is T L / (G J) = 0.01397 rad, 0.140 mm at r = 10.
- ``half``: a 20 x 20 x 200 cantilever along +z (fixed z = 0, 100 N along
  -y on z = 200), then its x >= 0 half with a symmetric restraint (type 2)
  on x = 0 and 50 N. Hand: F L^3 / (3 E I) = 0.0952 mm (plus shear).
- ``lug``: 75 x 30 x 10 plate, x -15..60, a 10 mm hole on the origin; fixed
  at x = 60; ``AddBearingLoad`` with Nothing, then a coordinate-system
  feature at the origin; 2000 N along -x. Hand: reaction 2000 N along +x.
- ``setup``: a 10 x 10 x 100 bar along +x: a fixture, a force, a symmetry
  fixture, a torque about a reference axis and a mesh control; the listing
  (``Type``, ``Name``, ``EntityCount``, ``State``), then
  ``DeleteLoadsAndRestraints`` / ``DeleteMeshControl`` on each.
- ``mesh``: 100 x 40 x 5 plate with an 8 mm centre hole, fixed at x = -50,
  1000 N pull on x = 50; default mesh, then a 0.5 mm control on the hole.
  Hand: net-section 6.25 MPa, Kt 2.51 -> 15.7 MPa at the hole.
- ``probe``: the 10 x 10 x 100 bar, 1000 N pull; ``GetDisplacementAtPoints``,
  ``GetDisplacementForEntities``, ``GetStressForEntities2`` by node,
  ``GetNodeDataFromEntity``, ``GetNodeLocation``. Hand: ux = F x / (E A),
  0.00238 mm at 50, 0.00476 at 100; 10 MPa.
- ``comp``: a steel and an aluminium 10 x 10 x 50 bar bonded end to end in
  an assembly, fixed at x = 0, 1000 N pull at x = 100; each component as the
  entity of the results calls.
"""

from __future__ import annotations

import asyncio
import glob
import os
import sys
import time

from solidworks_mcp.adapters.base import ExtrusionParameters
from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter
from solidworks_mcp.adapters.solidworks import simulation as S
from solidworks_mcp.adapters.solidworks.io import _sw_type_info

CASES = ("shaft", "half", "lug", "setup", "mesh", "probe", "comp", "axis", "remove", "nodes")
VON, MPA, MM = 9, 3, 0


def p(*a):
    print(*a, flush=True)


def template(kind="Part.PRTDOT"):
    found = sorted(glob.glob(rf"C:\ProgramData\SOLIDWORKS\SOLIDWORKS 20*\templates\{kind}"))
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
        r = await (a.add_rectangle(*args) if kind == "rect" else a.add_circle(*args))
        assert r.is_success, r.error
    assert (await a.exit_sketch()).is_success
    r = await a.create_extrusion(ExtrusionParameters(depth=depth, merge_result=merge))
    assert r.is_success, r.error


async def study(a, name, fixed, load=None, value=1000.0, **kw):
    """Material, a static study, a fixture on ``fixed`` and a normal force."""
    p("material", (await a.set_material("Plain Carbon Steel")).status)
    r = await a.create_study(name)
    p("study", r.status, r.error)
    r = await a.add_fixture(fixed, "fixed")
    p("fixture", r.status, r.error, (r.data or {}).get("name"))
    if load is not None:
        r = await a.add_load(load, "force", value, **kw)
        p("force", r.status, r.error, (r.data or {}).get("name"))


def raw(a, label, fn):
    r = a._sim(label, fn)
    p(label, r.status, r.data if r.is_success else r.error)
    return r


def faces(sess, points):
    return sess.resolve_faces(points)[0]


def solve(sess, st, size=None):
    p("mesh", tryp("  _mesh", lambda: S._mesh(sess, st, "high", size)))
    st = sess.flag(st, "RunAnalysis")
    t0 = time.perf_counter()
    code = st.RunAnalysis()
    p("run", code, f"{time.perf_counter() - t0:.1f}s")
    return code


def results(sess, st):
    res = sess.flag(
        st.Results, "GetMinMaxDisplacement", "GetReactionForcesAndMoments", "GetMinMaxStress"
    )
    null = S._variant("dispatch", None)
    for label, comp in (("UX", 0), ("UY", 1), ("UZ", 2), ("URES", 3)):
        tryp(label, lambda c=comp: res.GetMinMaxDisplacement(c, 1, null, MM, S._out_int()))
    tryp("VON", lambda: res.GetMinMaxStress(VON, 0, 1, null, MPA, S._out_int()))
    tryp("reactions", lambda: res.GetReactionForcesAndMoments(0, null, 0, S._out_int()))
    return res


def torque(sess, st, ents, refdir, refgeom, value):
    lbc = sess.flag(st.LoadsAndRestraintsManager, "AddForce3")
    v = S._variant
    err = S._out_int()
    got = lbc.AddForce3(
        2, 0, refdir, 0, 0, 0, v("doubles", []), v("doubles", []), False, False, 0, 0,
        0, value, v("doubles", [1.0] * 6), False, False, v("entities", ents),
        v("dispatch", refgeom), False, err,
    )  # fmt: skip
    return got, S._code(err)


def restraint(sess, st, kind, ents):
    lbc = sess.flag(st.LoadsAndRestraintsManager, "AddRestraint")
    err = S._out_int()
    got = lbc.AddRestraint(kind, S._variant("entities", ents), S._variant("dispatch", None), err)
    return got, S._code(err)


def feature(a, name):
    model = _sw_type_info.flagged(a.currentModel, "IModelDoc2")
    return a._attempt(lambda: model.FeatureByName(name), default=None)


def listing(sess, st):
    lbc = sess.flag(st.LoadsAndRestraintsManager, "GetLoadsAndRestraints")
    rows = []
    for i in range(int(sess._try(lambda: lbc.Count, 0) or 0)):
        item = sess._try(lambda i=i: lbc.GetLoadsAndRestraints(i, S._out_int()))
        row = {"i": i}
        for key in ("Name", "Type", "EntityCount", "State", "RestraintType", "ForceType"):
            row[key] = sess._try(lambda o=item, k=key: getattr(o, k), "X")
        rows.append(row)
        p("  lbc", row)
    mesh = sess.flag(st.Mesh, "GetMeshControlAt")
    for i in range(int(sess._try(lambda: mesh.MeshControlCount, 0) or 0)):
        mc = sess._try(lambda i=i: mesh.GetMeshControlAt(i))
        p("  mesh control", i, {k: sess._try(lambda o=mc, k=k: getattr(o, k), "X") for k in ("Name", "ElementSize", "Ratio", "Units", "EntityCount", "State")})
    return rows


async def case_shaft(a):
    await extrude(a, "Right Plane", [("circle", (0, 0, 10))], 180)
    pl = await a.create_reference_plane("Right Plane", offset=180)
    await extrude(a, pl.data["name"], [("circle", (0, 0, 15))], 20)
    axis = await a.create_axis("x")
    p("axis", axis.status, axis.data)
    await study(a, "Torque", [[0, 0, 5]])

    def fn(sess):
        st = sess.study(None)
        shoulder = faces(sess, [[190, 15, 0]])
        ax = feature(a, axis.data["name"]) if axis.is_success else None
        made = None
        for label, refdir, geom in (
            ("face refdir 2", 2, shoulder[0]),
            ("face refdir 0", 0, shoulder[0]),
            ("axis refdir 2", 2, ax),
            ("axis refdir 0", 0, ax),
        ):
            if os.environ.get("PROBE_TORQUE") and os.environ["PROBE_TORQUE"] not in label:
                continue
            try:
                got, err = torque(sess, st, shoulder, refdir, geom, 100.0)
                p("torque", label, got is not None, err)
                if got is not None and err in (0, None):
                    made = got
                    break
            except Exception as exc:  # noqa: BLE001
                p("torque", label, "raised", repr(exc)[:200])
        if made is None:
            return "no torque"
        for key in ("ForceType", "TorqueValue", "ForceValue", "Unit", "Name", "Type", "EntityCount"):
            tryp(f"  {key}", lambda k=key: getattr(made, k))
        if solve(sess, st) == 0:
            res = results(sess, st)
            mid = faces(sess, [[90, 10, 0]])
            tryp("VON on mid cylinder", lambda: _vals(res.GetStressForEntities2(True, VON, 1, S._variant("dispatch", None), S._variant("entities", mid), MPA, S._out_int())))
        p("HAND vM 110.3 MPa surface; twist 0.140 mm at r 10, x 180")
        return "ok"

    raw(a, "probe_shaft", fn)


def _vals(got):
    """Summarise a long flat result: length, first items, min and max."""
    seq = list(got) if got is not None else []
    nums = [x for x in seq if isinstance(x, (int, float))]
    return {"len": len(seq), "head": seq[:8], "min": min(nums, default=None), "max": max(nums, default=None)}


async def case_half(a):
    for label, rect, value, sym in (
        ("whole", (-10, -10, 10, 10), 100.0, False),
        ("half", (0, -10, 10, 10), 50.0, True),
    ):
        if label == "half":  # main made the first part
            assert (await a.create_part(template=template())).is_success
        await extrude(a, "Front Plane", [("rect", rect)], 200)
        await study(a, label, [[5, 0, 0]], [[5, 0, 200]], value, direction="Top Plane", reverse=True)

        def fn(sess, sym=sym, label=label):
            st = sess.study(None)
            if sym:
                got, err = restraint(sess, st, 2, faces(sess, [[0, 0, 100]]))
                p("symmetry", got is not None, err)
                tryp("  Type", lambda: got.Type)
                tryp("  RestraintType", lambda: got.RestraintType)
                tryp("  Name", lambda: got.Name)
            if solve(sess, st) == 0:
                results(sess, st)
            return label

        raw(a, f"probe_{label}", fn)
        if label == "whole":
            p("close", (await a.close_model(save=False)).status)
    p("HAND tip 0.0952 mm (bending only)")


async def case_lug(a):
    await extrude(a, "Front Plane", [("rect", (-15, -15, 60, 15)), ("circle", (0, 0, 5))], 10)
    await study(a, "Lug", [[60, 0, 5]])

    def make_cs(sess):
        model = sess.flag(a.currentModel, "ClearSelection2")
        model.ClearSelection2(True)
        fm = sess.flag(model.FeatureManager, "InsertCoordinateSystem")
        cs = tryp("InsertCoordinateSystem (nothing selected)", lambda: fm.InsertCoordinateSystem(False, False, False))
        if cs is None:
            import pythoncom
            from win32com.client import VARIANT

            ext = sess.flag(model.Extension, "SelectByID2")
            null = VARIANT(pythoncom.VT_DISPATCH, None)
            tryp("select origin", lambda: ext.SelectByID2("Point1@Origin", "EXTSKETCHPOINT", 0, 0, 0, False, 1, null, 0))
            cs = tryp("InsertCoordinateSystem (origin)", lambda: fm.InsertCoordinateSystem(False, False, False))
        if cs is not None:
            tryp("  cs name", lambda: cs.Name)
        return cs

    def fn(sess):
        st = sess.study(None)
        lbc = sess.flag(st.LoadsAndRestraintsManager, "AddBearingLoad")
        hole = faces(sess, [[5, 0, 5]])
        load = None
        attempts = [("Nothing", lambda: S._variant("dispatch", None))]
        if not os.environ.get("PROBE_SKIP_CS"):
            attempts.append(("coordinate system", lambda: S._variant("dispatch", make_cs(sess))))
        for label, cs in attempts:
            err = S._out_int()
            try:
                got = lbc.AddBearingLoad(cs(), hole[0], err)
                p("AddBearingLoad", label, got is not None, S._code(err))
                if got is not None and S._code(err) in (0, None):
                    load = got
                    break
            except Exception as exc:  # noqa: BLE001
                p("AddBearingLoad", label, "raised", repr(exc)[:200])
        if load is None:
            return "no bearing load"
        sess.flag(load, "BearingLoadBeginEdit", "BearingLoadEndEdit", "GetEntityCount")
        keys = ("BearingLoadUnit", "XDirectionValue", "YDirectionValue", "Direction", "DistributionType", "XDirectionReverse", "YDirectionReverse")
        p("defaults", {k: sess._try(lambda k=k: getattr(load, k), "X") for k in keys})
        load.BearingLoadBeginEdit()
        tryp("  set unit N (0)", lambda: setattr(load, "BearingLoadUnit", 0))
        tryp("  set Direction 0", lambda: setattr(load, "Direction", 0))
        tryp("  set X 2000", lambda: setattr(load, "XDirectionValue", 2000.0))
        if os.environ.get("PROBE_REVERSE"):
            tryp("  set XDirectionReverse", lambda: setattr(load, "XDirectionReverse", True))
        p("EndEdit", load.BearingLoadEndEdit())
        p("read back", {k: sess._try(lambda k=k: getattr(load, k), "X") for k in keys + ("Name", "Type")})
        tryp("entity count", lambda: load.GetEntityCount())
        if solve(sess, st) == 0:
            results(sess, st)
        p("HAND reaction 2000 N (sign shows the load's direction)")
        return "ok"

    raw(a, "probe_lug", fn)


async def bar(a, pull=True):
    await extrude(a, "Right Plane", [("rect", (-5, -5, 5, 5))], 100)
    await study(a, "Bar", [[0, 0, 0]], [[100, 0, 0]], 1000.0, reverse=pull)


async def case_setup(a):
    await bar(a)
    axis = await a.create_axis("x")

    def fn(sess):
        st = sess.study(None)
        p("symmetry", restraint(sess, st, 2, faces(sess, [[50, 5, 0]])))
        ax = feature(a, axis.data["name"]) if axis.is_success else None
        p("torque (axis)", tryp("  add", lambda: torque(sess, st, faces(sess, [[100, 0, 0]]), 2, ax, 10.0)))
        mesh = sess.flag(st.Mesh, "ApplyMeshControl", "DeleteMeshControl", "GetMeshControlAt")
        err = S._out_int()
        mc = tryp("ApplyMeshControl", lambda: mesh.ApplyMeshControl(S._variant("entities", faces(sess, [[100, 0, 0]])), err))
        p("  err", S._code(err))
        rows = listing(sess, st)
        lbc = sess.flag(st.LoadsAndRestraintsManager, "DeleteLoadsAndRestraints")
        for row in rows:
            tryp(f"Delete {row['Name']}", lambda n=row["Name"]: lbc.DeleteLoadsAndRestraints(n))
            p("  count now", sess._try(lambda: lbc.Count, "X"))
        tryp("Delete missing", lambda: lbc.DeleteLoadsAndRestraints("Nope-9"))
        if mc is not None:
            name = sess._try(lambda: mc.Name)
            tryp(f"DeleteMeshControl {name}", lambda: mesh.DeleteMeshControl(name))
        p("mesh controls now", sess._try(lambda: mesh.MeshControlCount, "X"))
        tryp("DeleteMeshControl missing", lambda: mesh.DeleteMeshControl("Nope-9"))
        p("counts", sess.counts(st))
        return "ok"

    raw(a, "probe_setup", fn)


async def case_mesh(a):
    await extrude(a, "Front Plane", [("rect", (-50, -20, 50, 20)), ("circle", (0, 0, 4))], 5)
    await study(a, "Plate", [[-50, 0, 2.5]], [[50, 0, 2.5]], 1000.0, reverse=True)

    def fn(sess):
        st = sess.study(None)
        hole = faces(sess, [[4, 0, 2.5]])
        null = S._variant("dispatch", None)

        def hole_von():
            res = sess.flag(st.Results, "GetStressForEntities2")
            return _vals(res.GetStressForEntities2(True, VON, 1, null, S._variant("entities", hole), MPA, S._out_int()))

        if solve(sess, st) == 0:
            results(sess, st)
            tryp("VON on hole (default mesh)", hole_von)
        mesh = sess.flag(st.Mesh, "ApplyMeshControl", "GetDefaultElementSizeAndTolerance")
        err = S._out_int()
        mc = mesh.ApplyMeshControl(S._variant("entities", hole), err)
        p("ApplyMeshControl", mc is not None, S._code(err))
        if mc is None:
            return "no control"
        keys = ("Name", "ElementSize", "Ratio", "Units", "Layers", "UseSameElementSize", "EntityCount", "State")
        p("defaults", {k: sess._try(lambda k=k: getattr(mc, k), "X") for k in keys})
        sess.flag(mc, "MeshControlBeginEdit", "MeshControlEndEdit")
        if not os.environ.get("PROBE_NO_EDIT"):
            mc.MeshControlBeginEdit()
        mc.Units = MM
        mc.ElementSize = 0.5
        mc.Ratio = 1.5
        if not os.environ.get("PROBE_NO_EDIT"):
            p("EndEdit", mc.MeshControlEndEdit())
        p("read back", {k: sess._try(lambda k=k: getattr(mc, k), "X") for k in keys})
        if solve(sess, st) == 0:
            results(sess, st)
            tryp("VON on hole (controlled)", hole_von)
        p("HAND peak 15.7 MPa (Kt 2.51 x 6.25)")
        return "ok"

    raw(a, "probe_mesh", fn)


async def case_probe(a):
    await bar(a)

    def fn(sess):
        st = sess.study(None)
        if solve(sess, st) != 0:
            return "no solve"
        res = sess.flag(st.Results, "GetDisplacementAtPoints", "GetDisplacementForEntities", "GetStressForEntities2")
        null = S._variant("dispatch", None)
        end = faces(sess, [[100, 0, 0]])
        for label, pts in (
            ("mm flat", [50.0, 0.0, 0.0, 100.0, 0.0, 0.0]),
            ("m flat", [0.05, 0.0, 0.0, 0.1, 0.0, 0.0]),
        ):
            for comp in (0, 3):
                tryp(f"AtPoints {label} comp {comp}", lambda c=comp, q=pts: res.GetDisplacementAtPoints(c, 1, null, S._variant("doubles", q), MM, S._out_int()))
        tryp("AtPoints off model", lambda: res.GetDisplacementAtPoints(0, 1, null, S._variant("doubles", [500.0, 500.0, 500.0]), MM, S._out_int()))
        tryp("DispForEntities end face", lambda: _vals(res.GetDisplacementForEntities(0, 1, null, S._variant("entities", end), MM, S._out_int())))
        tryp("StressForEntities2 end face by node", lambda: _vals(res.GetStressForEntities2(True, VON, 1, null, S._variant("entities", end), MPA, S._out_int())))
        tryp("StressForEntities2 end face by element", lambda: _vals(res.GetStressForEntities2(False, VON, 1, null, S._variant("entities", end), MPA, S._out_int())))
        part = sess.flag(a.currentModel, "GetBodies2")
        body = list(part.GetBodies2(0, True))[0]
        tryp("StressForEntities2 body", lambda: _vals(res.GetStressForEntities2(True, VON, 1, null, S._variant("entities", [body]), MPA, S._out_int())))
        mesh = sess.flag(st.Mesh, "GetNodeDataFromEntity", "GetNodeLocation")
        nodes = tryp("GetNodeDataFromEntity end face", lambda: mesh.GetNodeDataFromEntity(end[0], S._out_int()))
        if nodes:
            first = list(nodes)[:3]
            for n in first:
                x, y, z = S._out_double(), S._out_double(), S._out_double()
                tryp(f"GetNodeLocation {n}", lambda n=n: (mesh.GetNodeLocation(int(n), x, y, z), S._code(x), S._code(y), S._code(z)))
        p("HAND ux 0.00238 mm at 50, 0.00476 at 100; vM 10 MPa")
        return "ok"

    raw(a, "probe_probe", fn)


async def case_comp(a):
    import probe_assembly_simulation as A

    os.makedirs(A.FOLDER, exist_ok=True)
    steel = await A.make_part(a, "pc_steel", "Right Plane", (-5, -5, 5, 5), 50, "Plain Carbon Steel")
    alu = await A.make_part(a, "pc_alu", "Right Plane", (-5, -5, 5, 5), 50, "6061 Alloy")
    names = await A.make_assembly(a, [(steel, 0, 0, 0), (alu, 50, 0, 0)])
    try:
        r = await a.create_study("Comp")
        p("study", r.status, r.error)
        r = await a.add_fixture([{"component": names[0], "point_mm": [0, 0, 0]}])
        p("fixture", r.status, r.error)
        r = await a.add_load([{"component": names[1], "point_mm": [50, 0, 0]}], "force", 1000.0, reverse=True)
        p("force", r.status, r.error)

        def fn(sess):
            st = sess.study(None)
            if solve(sess, st) != 0:
                return "no solve"
            results(sess, st)
            res = sess.flag(st.Results, "GetDisplacementForEntities", "GetStressForEntities2")
            null = S._variant("dispatch", None)
            assembly = _sw_type_info.flagged(a.currentModel, "IAssemblyDoc")
            comps = A._find_components(a, assembly, names)
            for name in names:
                comp = comps[name]
                tryp(f"VON {name} (component)", lambda c=comp: _vals(res.GetStressForEntities2(True, VON, 1, null, S._variant("entities", [c]), MPA, S._out_int())))
                tryp(f"URES {name} (component)", lambda c=comp: _vals(res.GetDisplacementForEntities(3, 1, null, S._variant("entities", [c]), MM, S._out_int())))
                bodies = a._attempt(lambda c=comp: list(c.GetBodies2(0)), default=None) or []
                p(f"  {name} bodies", len(bodies))
                if bodies:
                    tryp(f"VON {name} (body)", lambda b=bodies: _vals(res.GetStressForEntities2(True, VON, 1, null, S._variant("entities", b), MPA, S._out_int())))
            p("HAND 10 MPa each; alu end ux 0.00963, steel 0.00238")
            return "ok"

        raw(a, "probe_comp", fn)
    finally:
        p("close assembly", (await a.close_model(save=False)).status)
        A.close_scratch(a)


async def case_axis(a):
    """A reference axis from a selected cylinder face, then a torque about it."""
    await extrude(a, "Right Plane", [("circle", (0, 0, 10))], 200)
    await study(a, "Torque", [[0, 0, 5]])
    from solidworks_mcp.adapters.solidworks.features import _feature_count

    def fn(sess):
        st = sess.study(None)
        cyl = faces(sess, [[100, 10, 0]])
        from solidworks_mcp.adapters.solidworks.face_selection import FaceInspector
        insp = FaceInspector(a)
        fid = insp.summary(cyl[0])["face_id"]
        d = insp.describe_one(fid)
        p("cylinder", {k: d.get(k) for k in ("axis_point_mm", "axis", "radius_mm", "convexity")})
        model = sess.flag(a.currentModel, "ClearSelection2", "InsertAxis2", "FeatureByPositionReverse", "FeatureByName")
        sel = sess.flag(model.SelectionManager, "CreateSelectData")
        before = _feature_count(a)
        model.ClearSelection2(True)
        data = sel.CreateSelectData()
        sess.flag(cyl[0], "Select4")
        p("Select4", tryp("  select", lambda: cyl[0].Select4(False, data)))
        p("InsertAxis2", tryp("  insert", lambda: model.InsertAxis2(True)))
        model.ClearSelection2(True)
        after = _feature_count(a)
        p("features", before, after)
        newest = tryp("FeatureByPositionReverse(0)", lambda: model.FeatureByPositionReverse(0))
        name = sess._try(lambda: newest.Name) if newest is not None else None
        p("newest name", name, sess._try(lambda: newest.GetTypeName2()) if newest is not None else None)
        ax = feature(a, name or "Axis1")
        p("axis feature", ax is not None)
        sign = float(os.environ.get("PROBE_SIGN", "1"))
        got, err = torque(sess, st, cyl, 2, ax, 100.0 * sign)
        p("torque", got is not None, err)
        if got is None:
            return "no torque"
        if solve(sess, st) == 0:
            res = sess.flag(results(sess, st), "GetDisplacementForEntities", "GetStressForEntities2")
            mesh = sess.flag(st.Mesh, "GetNodeDataFromEntity")
            part = sess.flag(a.currentModel, "GetBodies2")
            body = list(part.GetBodies2(0, True))[0]
            nodes = list(mesh.GetNodeDataFromEntity(body, S._out_int()))
            rows = [nodes[i:i + 4] for i in range(0, len(nodes), 4)]
            # the free end, top of the shaft: x 0.2, y 0.01, z 0
            best = min(rows, key=lambda r: (r[1] - 0.2) ** 2 + (r[2] - 0.01) ** 2 + r[3] ** 2)
            p("node", best)
            null = S._variant("dispatch", None)
            for comp, label in ((1, "UY"), (2, "UZ")):
                vals = list(res.GetDisplacementForEntities(comp, 1, null, S._variant("entities", [body]), MM, S._out_int()))
                p(label, dict(zip(vals[0::2], vals[1::2])).get(best[0]))
            mid = faces(sess, [[100, 10, 0]])
            tryp("VON on cylinder", lambda: _vals(res.GetStressForEntities2(True, VON, 1, null, S._variant("entities", mid), MPA, S._out_int())))
        p("HAND vM 110.3 MPa; +T right-hand about +x would give UZ > 0 at (200, 10, 0)")
        return "ok"

    raw(a, "probe_axis", fn)


async def case_remove(a):
    """Every item kind on an assembly study: Type codes, names, deletes."""
    import probe_assembly_simulation as A

    os.makedirs(A.FOLDER, exist_ok=True)
    pa, pb = await A.plates(a, hole=True)
    names = await A.make_assembly(a, [(pa, 50, 0, 0), (pb, 0, 0, 10)])
    ca, cb = names
    try:
        steps = (
            ("study", a.create_study("Remove")),
            ("fixture", a.add_fixture([{"component": ca, "point_mm": [0, 10, 5]}])),
            ("contact", a.add_contact_set(
                [{"component": ca, "point_mm": [60, 40, 10]}],
                [{"component": cb, "point_mm": [40, 40, 0]}],
            )),
            ("pin", a.add_pin_connector(
                [{"component": ca, "point_mm": [30, 25, 5]}],
                [{"component": cb, "point_mm": [80, 25, 5]}],
            )),
            ("pressure", a.add_load([{"component": cb, "point_mm": [100, 25, 5]}], "pressure", 1.0)),
            ("remote", a.add_remote_load(
                [{"component": cb, "point_mm": [100, 10, 5]}], [10.0, 0.0, 0.0], [200.0, 0.0, 0.0], "rigid"
            )),
            ("gravity", a.add_gravity("Top Plane")),
        )
        for label, call in steps:
            r = await call
            p(label, r.status, r.error, (r.data or {}).get("name") if isinstance(r.data, dict) else None)

        def fn(sess):
            st = sess.study(None)
            listing(sess, st)
            cm = sess.flag(st.ContactManager, "GetContactSetAt", "DeleteContactSet")
            count = sess._try(lambda: cm.ContactSetCount, "X")
            p("ContactSetCount", count)
            contacts = []
            for i in range(int(count or 0)):
                cs = sess._try(lambda i=i: cm.GetContactSetAt(i))
                row = {k: sess._try(lambda k=k, c=cs: getattr(c, k), "X") for k in ("ContactName", "ContactSetType", "State", "SourceEntityCount", "TargetEntityCount", "Name")}
                p("  contact", i, row)
                contacts.append(row["ContactName"])
            lbc = sess.flag(st.LoadsAndRestraintsManager, "GetLoadsAndRestraints", "DeleteLoadsAndRestraints")
            pin = None
            for i in range(int(lbc.Count)):
                item = lbc.GetLoadsAndRestraints(i, S._out_int())
                if sess._try(lambda o=item: int(o.Type)) == 34:
                    pin = sess._try(lambda o=item: o.Name)
            p("delete pin", pin, tryp("  DeleteLoadsAndRestraints", lambda: lbc.DeleteLoadsAndRestraints(pin)))
            p("  lbc count", lbc.Count)
            for name in contacts:
                p("delete contact", name, tryp("  DeleteContactSet", lambda n=name: cm.DeleteContactSet(n)))
            p("  ContactSetCount", sess._try(lambda: cm.ContactSetCount, "X"))
            tryp("DeleteContactSet missing", lambda: cm.DeleteContactSet("Nope-9"))
            listing(sess, st)
            return "ok"

        raw(a, "probe_remove", fn)
    finally:
        p("close assembly", (await a.close_model(save=False)).status)
        A.close_scratch(a)


async def case_nodes(a):
    """Node coordinates on an assembly: component vs body, against Transform2."""
    import probe_assembly_simulation as A
    from solidworks_mcp.adapters.solidworks.io import _component_pairs

    os.makedirs(A.FOLDER, exist_ok=True)
    steel = await A.make_part(a, "pn_steel", "Right Plane", (-5, -5, 5, 5), 50, "Plain Carbon Steel")
    alu = await A.make_part(a, "pn_alu", "Right Plane", (-5, -5, 5, 5), 50, "6061 Alloy")
    names = await A.make_assembly(a, [(steel, 0, 0, 0), (alu, 50, 0, 0)])
    try:
        await a.create_study("Nodes")
        await a.add_fixture([{"component": names[0], "point_mm": [0, 0, 0]}])
        await a.add_load([{"component": names[1], "point_mm": [50, 0, 0]}], "force", 1000.0, reverse=True)

        def bbox(flat):
            vals = list(flat or [])
            rows = [vals[i:i + 4] for i in range(0, len(vals), 4)]
            if not rows:
                return None
            return {"n": len(rows), "min_mm": [round(min(r[k] for r in rows) * 1000, 3) for k in (1, 2, 3)], "max_mm": [round(max(r[k] for r in rows) * 1000, 3) for k in (1, 2, 3)]}

        def fn(sess):
            st = sess.study(None)
            if solve(sess, st) != 0:
                return "no solve"
            mesh = sess.flag(st.Mesh, "GetNodeDataFromEntity")
            assembly = _sw_type_info.flagged(a.currentModel, "IAssemblyDoc")
            for name, comp in _component_pairs(a, assembly):
                tr = a._attempt(lambda c=comp: list(c.Transform2.ArrayData))
                p(name, "transform", [round(v, 6) for v in tr] if tr else None)
                tryp(f"  nodes of {name} (component)", lambda c=comp: bbox(mesh.GetNodeDataFromEntity(c, S._out_int())))
                bodies = a._attempt(lambda c=comp: list(c.GetBodies2(0)), default=None) or []
                for b in bodies:
                    tryp(f"  nodes of {name} (body)", lambda b=b: bbox(mesh.GetNodeDataFromEntity(b, S._out_int())))
            p("HAND: inserted at centre (0,0,0) and (50,0,0): steel x -25..25, alu 25..75 in the assembly; parts 0..50")
            return "ok"

        raw(a, "probe_nodes", fn)
    finally:
        p("close assembly", (await a.close_model(save=False)).status)
        A.close_scratch(a)


async def main(case):
    a = PyWin32Adapter({})
    await a.connect()
    try:
        if case in ("comp", "remove", "nodes"):
            await globals()[f"case_{case}"](a)
            return
        assert (await a.create_part(template=template())).is_success
        try:
            await globals()[f"case_{case}"](a)
        finally:
            p("close", (await a.close_model(save=False)).status)
    finally:
        await a.disconnect()


if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in CASES:
        sys.exit(f"usage: probe_setup_controls.py {{{'|'.join(CASES)}}}")
    sys.path.insert(0, os.path.dirname(__file__))
    asyncio.run(main(sys.argv[1]))
