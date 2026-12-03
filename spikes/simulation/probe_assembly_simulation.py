r"""Probe: simulation studies on assemblies (add-assembly-simulation, task 1.1).

One case per process, in process through ``PyWin32Adapter._sim``:

    $env:PYTHONPATH = "src"
    .venv\Scripts\python.exe -u spikes\simulation\probe_assembly_simulation.py <case>

Parts are built with the adapter's own tools, saved to a temp folder and
inserted into a new assembly at given offsets (the part origin goes to the
offset; no mates). Simulation is then driven raw, since the tools refuse
assemblies so far. Faces come from ``FaceEdgeSelector.component_faces`` and
``face_at_point``, the path ``add_mate`` uses (points in part coordinates).

- ``bar``: a 10 x 10 x 50 steel bar and a second one at x = 50, both saved
  in Plain Carbon Steel; the second component is set to 6061 Alloy with
  ``SetLibraryMaterialToAllBodiesByCompName``; fixed at x = 0, 1000 N axial
  on x = 100. Hand: F (L/(E1 A) + L/(E2 A)) = 0.00963 mm (210 / 69 GPa).
Plates are 100 x 50 x 10 (Front Plane sketch: x 0..100, y 0..50, extruded
+z 0..10).

- ``contact``: two plates stacked in z; global contact read and set;
  ``CreateContactSet`` tried with type values 0-3 on the touching faces.
- ``bolt``: a lap joint: A (hole at part x 25) placed at x = 50, B (hole at
  part x 75) placed at z = 10, so both holes sit at assembly (75, 25). A is
  fixed at its far end, B's top is pulled +z with 1000 N, global contact no
  penetration; ``AddBoltConnector`` on the hole cylinders; connector forces.
- ``pin``: the same plates, ``AddPinConnector`` on the hole cylinders, keyed;
  B's x = 0 end pulled -x with 1000 N; global contact free.
- ``freq``: two 20 x 20 x 200 steel bars end to end, bonded, fixed at x = 0,
  a frequency study (hand f1 104.8 Hz); then global contact no penetration
  and solve again.
"""

from __future__ import annotations

import asyncio
import glob
import os
import sys
import tempfile
import time

from solidworks_mcp.adapters.base import ExtrusionParameters
from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter
from solidworks_mcp.adapters.solidworks import simulation as S
from solidworks_mcp.adapters.solidworks.face_selection import FaceEdgeSelector
from solidworks_mcp.adapters.solidworks.io import _find_components, _sw_type_info

CASES = ("bar", "contact", "bolt", "pin", "freq")
FOLDER = os.path.join(tempfile.gettempdir(), "probe_assembly_sim")


def p(*a):
    print(*a, flush=True)


def template(kind):
    found = sorted(glob.glob(rf"C:\ProgramData\SOLIDWORKS\SOLIDWORKS 20*\templates\{kind}"))
    return found[-1] if found else None


async def make_part(a, name, plane, rect, depth, material, holes=()):
    """A block (and through holes) saved as FOLDER/name.SLDPRT; returns the path."""
    assert (await a.create_part(template=template("Part.PRTDOT"))).is_success
    assert (await a.create_sketch(plane)).is_success
    assert (await a.add_rectangle(*rect)).is_success
    for cx, cy, r in holes:
        assert (await a.add_circle(cx, cy, r)).is_success
    assert (await a.exit_sketch()).is_success
    made = await a.create_extrusion(ExtrusionParameters(depth=depth))
    assert made.is_success, made.error
    assert (await a.set_material(material)).is_success
    path = os.path.join(FOLDER, f"{name}.SLDPRT")
    if os.path.exists(path):
        os.remove(path)
    saved = await a.save_file(path)
    assert saved.is_success, saved.error
    p("part", name, path)
    return path


async def make_assembly(a, parts):
    """parts: [(path, x, y, z)]; returns the component names in order."""
    made = await a.create_assembly(template=template("Assembly.ASMDOT"))
    assert made.is_success, made.error
    names = []
    for path, x, y, z in parts:
        got = await a.insert_component(path, x, y, z)
        assert got.is_success, got.error
        names.append(got.data["component"])
        p("inserted", got.data)
    p("components", (await a.list_components()).data)
    return names


def comp_face(a, name, point):
    model = a.currentModel
    assembly = _sw_type_info.flagged(model, "IAssemblyDoc")
    comp = _find_components(a, assembly, [name])[name]
    sel = FaceEdgeSelector(a)
    return sel.face_at_point(sel.component_faces(comp), point).handle


def edge_near(a, face, point_mm):
    """The edge of ``face`` closest to ``point_mm`` (part coordinates)."""
    _sw_type_info.flagged(face, "IFace2")
    q = [c / 1000.0 for c in point_mm]
    best = None
    for edge in a._attempt(lambda: a._get_attr_or_call(face, "GetEdges"), default=None) or ():
        edge = _sw_type_info.flagged(edge, "IEdge")
        got = a._attempt(lambda e=edge: list(e.GetClosestPointOn(*q)), default=None)
        if not got:
            continue
        d = sum((got[k] - q[k]) ** 2 for k in range(3)) ** 0.5
        if best is None or d < best[0]:
            best = (d, edge)
    p("edge near", point_mm, None if best is None else round(best[0] * 1000, 4), "mm away")
    return None if best is None else best[1]


def new_study(sess, name, kind=0):
    model = sess.flag(sess._adapter.currentModel, "ForceRebuild3")
    model.ForceRebuild3(False)
    mgr = sess.manager()
    err = S._out_int()
    st = mgr.CreateNewStudy3(name, kind, 0, err)
    p("study", name, st is not None, S._code(err))
    mgr.ActiveStudy = int(mgr.StudyCount) - 1
    return st


def global_contact(sess, st, label):
    cm = sess.flag(st.ContactManager, "GetGlobalContact", "SetGlobalContact")
    for args in ((), (S._out_int(), S._out_int())):
        try:
            p(f"GetGlobalContact{len(args)} {label}", cm.GetGlobalContact(*args), [S._code(x) for x in args])
        except Exception as exc:  # noqa: BLE001 - a probe reports every failure
            p(f"GetGlobalContact{len(args)} {label} raised", repr(exc)[:200])
    return cm


def set_global(sess, st, kind):
    cm = global_contact(sess, st, "before")
    try:
        p("SetGlobalContact", kind, cm.SetGlobalContact(kind, 0))
    except Exception as exc:  # noqa: BLE001
        p("SetGlobalContact raised", repr(exc)[:200])
    global_contact(sess, st, "after")


def fix(sess, st, faces):
    lbc = sess.flag(st.LoadsAndRestraintsManager, "AddRestraint", "AddForce3")
    err = S._out_int()
    r = lbc.AddRestraint(0, S._variant("entities", faces), S._variant("dispatch", None), err)
    p("AddRestraint", r is not None, S._code(err))


def push(sess, st, faces, value):
    """Normal force: positive pushes into the face, negative pulls."""
    lbc = sess.flag(st.LoadsAndRestraintsManager, "AddForce3")
    err = S._out_int()
    v = S._variant
    f = lbc.AddForce3(
        1, 0, -1, 0, 0, 0, v("doubles", []), v("doubles", []), False, False, 0, 0, 0, value,
        v("doubles", [1.0] * 6), False, False, v("entities", faces), v("dispatch", None), False, err,
    )  # fmt: skip
    p("AddForce3", value, f is not None, S._code(err))


def solve(sess, st):
    p("mesh", S._mesh(sess, st, "high", None))
    st = sess.flag(st, "RunAnalysis")
    t0 = time.perf_counter()
    code = st.RunAnalysis()
    p("run", code, f"{time.perf_counter() - t0:.1f}s")
    return code


def static_results(sess, st):
    res = sess.flag(st.Results, "GetMinMaxDisplacement", "GetReactionForcesAndMoments")
    null = S._variant("dispatch", None)
    p("URES", sess._try(lambda: res.GetMinMaxDisplacement(3, 1, null, 0, S._out_int()), "X"))
    p("UX", sess._try(lambda: res.GetMinMaxDisplacement(0, 1, null, 0, S._out_int()), "X"))
    p("reactions", sess._try(lambda: res.GetReactionForcesAndMoments(0, null, 0, S._out_int()), "X"))
    return res


def connector_forces(sess, st, res):
    lbc = sess.flag(st.LoadsAndRestraintsManager, "GetLoadsAndRestraints")
    sess.flag(res, "GetConnectorForces2", "GetConnectorForces")
    for i in range(int(sess._try(lambda: lbc.Count, 0) or 0)):
        item = sess._try(lambda i=i: lbc.GetLoadsAndRestraints(i, S._out_int()))
        name = sess._try(lambda o=item: o.Name, "?")
        kind = sess._try(lambda o=item: o.Type, "?")
        p("lbc", i, name, "type", kind)
        for fn in ("GetConnectorForces2", "GetConnectorForces"):
            for units in (0, 1):
                try:
                    got = getattr(res, fn)(1, name, units, S._out_int())
                    p(f"  {fn}(units={units})", got)
                except Exception as exc:  # noqa: BLE001
                    p(f"  {fn}(units={units}) raised", repr(exc)[:160])


async def case_bar(a):
    steel = await make_part(a, "bar_steel", "Right Plane", (-5, -5, 5, 5), 50, "Plain Carbon Steel")
    alu = await make_part(a, "bar_alu", "Right Plane", (-5, -5, 5, 5), 50, "Plain Carbon Steel")
    names = await make_assembly(a, [(steel, 0, 0, 0), (alu, 50, 0, 0)])

    def fn(sess):
        st = new_study(sess, "Bar")
        sm = sess.flag(st.SolidManager, "GetComponentAt", "SetLibraryMaterialToAllBodiesByCompName")
        for i in range(int(sm.ComponentCount)):
            comp = sm.GetComponentAt(i, S._out_int())
            p("study component", i, sess._try(lambda c=comp: c.ComponentName, "?"))
        for lib in ("SOLIDWORKS Materials", "solidworks materials"):
            try:
                p("SetLibraryMaterialToAllBodiesByCompName", lib, sm.SetLibraryMaterialToAllBodiesByCompName(names[1], lib, "6061 Alloy"))
            except Exception as exc:  # noqa: BLE001
                p("SetLibraryMaterial... raised", lib, repr(exc)[:200])
        p("steel material", sm.SetLibraryMaterialToAllBodiesByCompName(names[0], "SOLIDWORKS Materials", "Plain Carbon Steel"))
        if os.environ.get("PROBE_BOND"):
            # An explicit bonded set (code 1) between the touching ends.
            cm = sess.flag(st.ContactManager, "CreateContactSet")
            err = S._out_int()
            cs = cm.CreateContactSet(
                1,
                S._variant("entities", [comp_face(a, names[0], [50, 0, 0])]),
                S._variant("entities", [comp_face(a, names[1], [0, 0, 0])]),
                err,
            )
            p("bonded set", cs is not None, S._code(err))
        fix(sess, st, [comp_face(a, names[0], [0, 0, 0])])
        push(sess, st, [comp_face(a, names[1], [50, 0, 0])], 1000.0)
        code = solve(sess, st)
        p("results present", sess._try(lambda: st.Results) is not None)
        if code == 0 and sess._try(lambda: st.Results) is not None:
            static_results(sess, st)
        p("HAND series 0.009627 mm (steel+alu), all steel 0.004762 mm")
        return "ok"

    p(a._sim("probe_bar", fn).status)


async def plates(a, hole):
    pa = await make_part(
        a, "plate_a", "Front Plane", (0, 0, 100, 50), 10, "Plain Carbon Steel",
        [(25, 25, 5)] if hole else [],
    )  # fmt: skip
    pb = await make_part(
        a, "plate_b", "Front Plane", (0, 0, 100, 50), 10, "Plain Carbon Steel",
        [(75, 25, 5)] if hole else [],
    )  # fmt: skip
    return pa, pb


async def case_contact(a):
    pa, pb = await plates(a, hole=False)
    names = await make_assembly(a, [(pa, 0, 0, 0), (pb, 0, 0, 10)])

    def fn(sess):
        st = new_study(sess, "Contact")
        global_contact(sess, st, "default")
        set_global(sess, st, 2)
        cm = sess.flag(st.ContactManager, "CreateContactSet", "CreateContactSet2", "GetContactSetAt")
        top_a = comp_face(a, names[0], [50, 25, 10])
        bottom_b = comp_face(a, names[1], [50, 25, 0])
        for kind in range(4):
            err = S._out_int()
            try:
                cs = cm.CreateContactSet(kind, S._variant("entities", [top_a]), S._variant("entities", [bottom_b]), err)
                p("CreateContactSet", kind, cs is not None, S._code(err), sess._try(lambda c=cs: c.ContactName, "?"), sess._try(lambda c=cs: c.ContactSetType, "?"))
            except Exception as exc:  # noqa: BLE001
                p("CreateContactSet", kind, "raised", repr(exc)[:200])
        p("ContactSetCount", sess._try(lambda: cm.ContactSetCount, "X"))
        return "ok"

    p(a._sim("probe_contact", fn).status)


async def case_joint(a, kind):
    pa, pb = await plates(a, hole=True)
    names = await make_assembly(a, [(pa, 50, 0, 0), (pb, 0, 0, 10)])

    def fn(sess):
        st = new_study(sess, kind.title())
        set_global(sess, st, 2 if kind == "bolt" else 1)
        lbc = sess.flag(st.LoadsAndRestraintsManager, "AddBoltConnector", "AddPinConnector")
        hole_a = comp_face(a, names[0], [30, 25, 5])  # r 5 around part (25, 25)
        hole_b = comp_face(a, names[1], [80, 25, 5])  # r 5 around part (75, 25)
        if kind == "bolt":
            # head on B's top face edge, nut on A's bottom: try cylinders first.
            head = edge_near(a, hole_b, [80, 25, 10])  # B's hole at its top face
            nut = edge_near(a, hole_a, [30, 25, 0])  # A's hole at its bottom face
            for label, ents in (("edges", ([head], [nut])),):
                err = S._out_int()
                try:
                    bolt = lbc.AddBoltConnector(0, S._variant("entities", ents[0]), S._variant("entities", ents[1]), err)
                    p("AddBoltConnector", label, bolt is not None, S._code(err))
                    if bolt is not None:
                        sess.flag(bolt, "BoltConnectorBeginEdit", "BoltConnectorEndEdit", "SetLibraryMaterial")
                        bolt.BoltConnectorBeginEdit()
                        bolt.BoltShankDiameterValue = 10.0
                        # Zero preload opens a modal warning at RunAnalysis.
                        p("  preload type", sess._try(lambda: bolt.PreLoadForceType, "?"))
                        bolt.PreLoadForceValue = 1.0
                        p("  units", sess._try(lambda: bolt.BoltShankDiameterUnit, "?"))
                        p("  SetLibraryMaterial", sess._try(lambda: bolt.SetLibraryMaterial("SOLIDWORKS Materials", "Alloy Steel"), "X"))
                        p("  EndEdit", bolt.BoltConnectorEndEdit())
                        p("  read back shank", sess._try(lambda: bolt.BoltShankDiameterValue, "?"), "head", sess._try(lambda: bolt.HeadDiameterValue, "?"))
                except Exception as exc:  # noqa: BLE001
                    p("AddBoltConnector", label, "raised", repr(exc)[:200])
            # A local no-penetration set between the plates (type 0); without it
            # RunAnalysis opens "Contact is not defined for bolt connectors".
            cm = sess.flag(st.ContactManager, "CreateContactSet")
            err = S._out_int()
            cs = cm.CreateContactSet(
                0,
                S._variant("entities", [comp_face(a, names[0], [90, 25, 10])]),
                S._variant("entities", [comp_face(a, names[1], [90, 25, 0])]),
                err,
            )
            p("local contact", cs is not None, S._code(err))
            fix(sess, st, [comp_face(a, names[0], [100, 25, 5])])  # A's far end
            push(sess, st, [comp_face(a, names[1], [20, 25, 10])], -1000.0)  # pull B's top +z
        else:
            err = S._out_int()
            try:
                pin = lbc.AddPinConnector(S._variant("entities", [hole_a]), S._variant("entities", [hole_b]), err)
                p("AddPinConnector", pin is not None, S._code(err))
                if pin is not None:
                    sess.flag(pin, "PinConnectorBeginEdit", "PinConnectorEndEdit")
                    pin.PinConnectorBeginEdit()
                    pin.IncludeTypeWithKey = True
                    p("  EndEdit", pin.PinConnectorEndEdit(), "key", sess._try(lambda: pin.IncludeTypeWithKey, "?"))
            except Exception as exc:  # noqa: BLE001
                p("AddPinConnector raised", repr(exc)[:200])
            if os.environ.get("PROBE_LOCAL_FREE"):
                # Test: does the global setting act? A local free set (type 2).
                cm = sess.flag(st.ContactManager, "CreateContactSet")
                err = S._out_int()
                cs = cm.CreateContactSet(
                    2,
                    S._variant("entities", [comp_face(a, names[0], [90, 25, 10])]),
                    S._variant("entities", [comp_face(a, names[1], [90, 25, 0])]),
                    err,
                )
                p("local free contact", cs is not None, S._code(err))
            fix(sess, st, [comp_face(a, names[0], [100, 25, 5])])
            push(sess, st, [comp_face(a, names[1], [0, 25, 5])], -1000.0)  # pull B's x = 0 end -x
        if solve(sess, st) == 0:
            res = static_results(sess, st)
            connector_forces(sess, st, res)
        p("HAND connector force 1000 N; reaction 1000 N")
        return "ok"

    p(a._sim(f"probe_{kind}", fn).status)


async def case_freq(a):
    b1 = await make_part(a, "long_1", "Right Plane", (-10, -10, 10, 10), 200, "Plain Carbon Steel")
    b2 = await make_part(a, "long_2", "Right Plane", (-10, -10, 10, 10), 200, "Plain Carbon Steel")
    names = await make_assembly(a, [(b1, 0, 0, 0), (b2, 200, 0, 0)])

    def fn(sess):
        for label, contact in (("bonded", None), ("no penetration", 2)):
            st = new_study(sess, f"Freq {label}", 1)
            st.FrequencyStudyOptions.NoOfFrequencies = 2
            if contact is not None:
                # A local set (SetGlobalContact does not change the solve).
                cm = sess.flag(st.ContactManager, "CreateContactSet")
                err = S._out_int()
                cs = cm.CreateContactSet(
                    0,  # no penetration
                    S._variant("entities", [comp_face(a, names[0], [200, 0, 0])]),
                    S._variant("entities", [comp_face(a, names[1], [0, 0, 0])]),
                    err,
                )
                p("local no-penetration", cs is not None, S._code(err))
            fix(sess, st, [comp_face(a, names[0], [0, 0, 0])])
            if solve(sess, st) == 0:
                res = sess.flag(st.Results, "GetResonantFrequencies")
                p("frequencies", label, sess._try(lambda r=res: r.GetResonantFrequencies(S._out_int()), "X"))
        st = new_study(sess, "Buckle bonded", 2)
        fix(sess, st, [comp_face(a, names[0], [0, 0, 0])])
        push(sess, st, [comp_face(a, names[1], [200, 0, 0])], 1000.0)
        if solve(sess, st) == 0:
            res = sess.flag(st.Results, "GetBucklingLoadFactors")
            p("buckling", sess._try(lambda: res.GetBucklingLoadFactors(S._out_int()), "X"))
        p("HAND f1 104.77 Hz; Euler factor 43.18")
        return "ok"

    p(a._sim("probe_freq", fn).status)


async def main(case):
    os.makedirs(FOLDER, exist_ok=True)
    a = PyWin32Adapter({})
    await a.connect()
    close_scratch(a)  # left open by an earlier case
    try:
        await {"bar": case_bar, "contact": case_contact, "freq": case_freq}.get(
            case, lambda ad: case_joint(ad, case)
        )(a)
    finally:
        if a.currentModel:  # the scratch assembly (never saved)
            p("close assembly", (await a.close_model(save=False)).status)
        close_scratch(a)
        await a.disconnect()


def close_scratch(a):
    """Close only the probe's own documents: those saved in FOLDER."""
    docs = a._attempt(lambda: a._get_attr_or_call(a.swApp, "GetDocuments"), default=None) or ()
    for doc in docs:
        path = str(a._attempt(lambda d=doc: a._get_attr_or_call(d, "GetPathName"), default="") or "")
        if path and os.path.normcase(path).startswith(os.path.normcase(FOLDER)):
            title = a._attempt(lambda d=doc: a._get_attr_or_call(d, "GetTitle"), default="")
            p("close scratch", path, a._attempt(lambda t=title: a.swApp.CloseDoc(t), default="X"))


if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in CASES:
        sys.exit(f"usage: probe_assembly_simulation.py {{{'|'.join(CASES)}}}")
    asyncio.run(main(sys.argv[1]))
