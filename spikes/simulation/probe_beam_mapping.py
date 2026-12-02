r"""Probe: which study body is which beam (add-beam-simulation, phase A).

A three-member frame (three groups of one ANSI pipe member, lengths 1000,
800 and 600 mm) plus a solid plate, in process through ``PyWin32Adapter._sim``:

1. counts and names: SolidManager bodies, BeamCount, model bodies and the
   feature types behind each;
2. non-mutating reads on each CWSolidBody (does anything differ for a body
   that is a beam?);
3. torsional constants 1000/2000/3000 mm4 on beams 0/1/2, then for each beam
   j: ConvertToSolidBody, list the remaining constants, ConvertToBeamBody on
   the member bodies until one returns 0 (that body was beam j), and find
   the new beam's index (the one with SOLIDWORKS' default constant);
4. ConvertToBeamBody on the plate, then back to solid.

No selection, no DeleteStudy. The part is closed without saving.

    $env:PYTHONPATH = "src"
    .venv\Scripts\python.exe -u spikes\simulation\probe_beam_mapping.py
"""

from __future__ import annotations

import asyncio
import sys

from fastmcp import FastMCP

from solidworks_mcp.adapters.base import ExtrusionParameters
from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter
from solidworks_mcp.adapters.solidworks import simulation as S
from solidworks_mcp.tools.weldments import register_weldment_tools


def p(*a):
    print(*a, flush=True)


def probe(sess, a):
    v = S._variant  # noqa: F841
    mgr = sess.manager()
    err = S._out_int()
    st = sess.flag(mgr.CreateNewStudy3("Map", 0, 0, err), "RunAnalysis", "CreateMesh")
    mgr.ActiveStudy = int(mgr.StudyCount) - 1
    comp = sess.flag(sess.flag(st.SolidManager, "GetComponentAt").GetComponentAt(0, S._out_int()), "GetSolidBodyAt")
    bm = sess.flag(st.BeamManager, "GetBeamBodyAt", "GetJointGroup", "GetBeamBodyByName")

    def solids():
        out = []
        for k in range(int(comp.SolidBodyCount)):
            sb = sess.flag(comp.GetSolidBodyAt(k, S._out_int()), "ConvertToBeamBody", "GetSolidBodyMaterial", "GetDefaultMaterial")
            out.append(sb)
        return out

    def beam(j):
        return sess.flag(bm.GetBeamBodyAt(j, S._out_int()), "BeamBeginEdit", "BeamEndEdit", "ConvertToSolidBody",
                         "GetBeamBodyMaterial")

    def tcs():
        return [round(float(sess._try(lambda j=j: beam(j).BeamTorsionalConstant, -1)) * 1e12, 3) for j in range(int(bm.BeamCount))]

    p("study err", S._code(err), "solids", int(comp.SolidBodyCount), "beams", int(bm.BeamCount))
    names = [str(sb.SolidBodyName) for sb in solids()]
    p("solid names", names)

    model = sess.flag(a.currentModel, "GetBodies2")
    for body in model.GetBodies2(0, False) or ():
        body = sess.flag(body, "GetFeatures")
        feats = [sess._try(lambda f=f: sess.flag(f, "GetTypeName2").GetTypeName2(), "?") for f in (body.GetFeatures() or ())]
        p("model body", sess._try(lambda: body.Name), feats)

    for k, sb in enumerate(solids()):
        mat = sess._try(lambda: sb.GetSolidBodyMaterial(), "X")
        p(f"solid {k} {names[k]}: material {'X' if mat == 'X' else (None if mat is None else 'obj')}"
          f" default {sess._try(lambda: sb.GetDefaultMaterial(), 'X') is not None}")
    for j in range(int(bm.BeamCount)):
        b = beam(j)
        p(f"beam {j}: type {sess._try(lambda: b.BeamType, 'X')} tc {sess._try(lambda: b.BeamTorsionalConstant, 'X')}"
          f" end1 {sess._try(lambda: b.BeamEnd1ConnectionType, 'X')} name {sess._try(lambda: b.BeamBodyName, 'X')}")
    for nm in names:
        r = sess._try(lambda nm=nm: bm.GetBeamBodyByName(nm, S._out_int()), "X")
        p(f"GetBeamBodyByName({nm!r}) -> {'X' if r == 'X' else (r is not None)}")

    for j in range(int(bm.BeamCount)):
        b = beam(j)
        b.BeamBeginEdit()
        b.BeamTorsionalConstant = (j + 1) * 1000e-12
        p(f"set tc beam {j}", b.BeamEndEdit())
    p("tcs", tcs())

    members = [k for k, nm in enumerate(names) if "Boss-Extrude" not in nm]
    for j in range(3):
        b = beam(j)
        want = (j + 1) * 1000.0
        p(f"[j={j}] tc {round(float(b.BeamTorsionalConstant) * 1e12, 3)} ConvertToSolidBody -> {sess._try(lambda: b.ConvertToSolidBody(), 'X')}"
          f" beams {int(bm.BeamCount)} tcs {tcs()}")
        found = None
        for k in members:
            sb = solids()[k]
            rc = sess._try(lambda: sb.ConvertToBeamBody(), "X")
            p(f"  ConvertToBeamBody solid {k} {names[k]} -> {rc} beams {int(bm.BeamCount)}")
            if rc == 0:
                found = k
                break
        cur = tcs()
        p(f"  body for beam {j}: {found} {names[found] if found is not None else ''}; tcs now {cur}")
        olds = {(i + 1) * 1000.0 for i in range(3)}
        new = [i for i, t in enumerate(cur) if t not in olds]
        if new:
            nb = beam(new[0])
            nb.BeamBeginEdit()
            nb.BeamTorsionalConstant = want * 1e-12
            nb.BeamEndEdit()
        p(f"  new beam index {new}; restored tcs {tcs()}")

    plate = [k for k, nm in enumerate(names) if "Boss-Extrude" in nm]
    if plate:
        sb = solids()[plate[0]]
        rc = sess._try(lambda: sb.ConvertToBeamBody(), "X")
        p(f"plate ConvertToBeamBody -> {rc} beams {int(bm.BeamCount)} tcs {tcs()}")
        cur = tcs()
        new = [i for i, t in enumerate(cur) if t not in {1000.0, 2000.0, 3000.0}]
        if new:
            r2 = sess._try(lambda: beam(new[0]).ConvertToSolidBody(), "X")
            p(f"plate back to solid -> {r2} beams {int(bm.BeamCount)} tcs {tcs()}")
    return "ok"


def plate_steps(sess, a):
    """The plate to a beam, one call at a time, as set_study_beams does."""
    mgr = sess.manager()
    if "viastudy" in sys.argv:
        st = sess.study(None)
        p("via sess.study", st.Name, "analysis", st.AnalysisType)
    elif "split" in sys.argv:
        st = sess.flag(sess.flag(mgr, "GetStudy").GetStudy(int(mgr.StudyCount) - 1), "RunAnalysis")
        p("existing study", st.Name)
    else:
        st = sess.flag(mgr.CreateNewStudy3("Plate", 0, 0, S._out_int()), "RunAnalysis", "CreateMesh")
        mgr.ActiveStudy = int(mgr.StudyCount) - 1
    comp = sess.flag(sess.flag(st.SolidManager, "GetComponentAt").GetComponentAt(0, S._out_int()), "GetSolidBodyAt")
    bm = sess.flag(st.BeamManager, "GetBeamBodyByName", "GetJointGroup")
    solids = [sess.flag(comp.GetSolidBodyAt(k, S._out_int()), "ConvertToBeamBody") for k in range(int(comp.SolidBodyCount))]
    names = [str(s.SolidBodyName) for s in solids]
    k = next(i for i, n in enumerate(names) if "Boss-Extrude" in n)

    def step(label, fn):
        try:
            p(label, "->", fn())
        except Exception as exc:  # noqa: BLE001
            p(label, "RAISED", exc)

    def joints():
        g = sess.flag(bm.GetJointGroup(S._out_int()), "JointsBeginEdit", "JointsEndEdit", "CalculateJoints")
        g.JointsBeginEdit()
        g.IncludeAllSelectedBeam = True
        g.IncludeTreatAsJointForClearanceLessThan = True
        g.CalculateJoints()
        return g.JointsEndEdit()

    if "nojoints" not in sys.argv:
        step("joints before", joints)
    if "truss" in sys.argv:
        y = next(i for i, n in enumerate(names) if n.endswith("[2])"))
        tb = sess.flag(bm.GetBeamBodyByName(names[y], S._out_int()), "BeamBeginEdit", "BeamEndEdit")
        tb.BeamBeginEdit()
        tb.BeamType = 1
        tb.BeamTorsionalConstant = 27800e-12
        tb.BeamShearY = 1.0
        tb.BeamShearZ = 1.0
        p("truss end", tb.BeamEndEdit(), names[y])
        step("joints after truss", joints)
    if "lookup2" in sys.argv:
        step("GetBeamBodyByName(plate) extra", lambda: bm.GetBeamBodyByName(names[k], S._out_int()))
    if "lookup" in sys.argv:
        step("GetBeamBodyByName(plate) first", lambda: bm.GetBeamBodyByName(names[k], S._out_int()))
    if "idle" in sys.argv:
        import time

        import pythoncom

        for _ in range(20):
            pythoncom.PumpWaitingMessages()
            time.sleep(0.1)
        p("idled 2 s")
    if "refetch" in sys.argv:
        comp2 = sess.flag(sess.flag(st.SolidManager, "GetComponentAt").GetComponentAt(0, S._out_int()), "GetSolidBodyAt")
        solids[k] = sess.flag(comp2.GetSolidBodyAt(k, S._out_int()), "ConvertToBeamBody")
        p("refetched", solids[k].SolidBodyName)
    if "restudy" in sys.argv:
        st2 = sess.flag(mgr.GetStudy(int(mgr.StudyCount) - 1), "RunAnalysis")
        comp2 = sess.flag(sess.flag(st2.SolidManager, "GetComponentAt").GetComponentAt(0, S._out_int()), "GetSolidBodyAt")
        solids[k] = sess.flag(comp2.GetSolidBodyAt(k, S._out_int()), "ConvertToBeamBody")
        p("refetched via study", solids[k].SolidBodyName)
    step("convert plate", lambda: solids[k].ConvertToBeamBody())
    beam = sess._try(lambda: bm.GetBeamBodyByName(names[k], S._out_int()))
    p("beam found", beam is not None, "count", int(bm.BeamCount))
    sess.flag(beam, "BeamBeginEdit", "BeamEndEdit", "ConvertToSolidBody")
    step("read type", lambda: beam.BeamType)
    step("read tc", lambda: beam.BeamTorsionalConstant)
    step("read shear", lambda: (beam.BeamShearY, beam.BeamShearZ))
    step("begin", lambda: beam.BeamBeginEdit())
    step("set type 0", lambda: setattr(beam, "BeamType", 0))
    step("end", lambda: beam.BeamEndEdit())
    step("joints after", joints)
    step("back to solid", lambda: beam.ConvertToSolidBody())
    step("joints final", joints)
    return "ok"


async def main():
    a = PyWin32Adapter({})
    await a.connect()
    mcp = FastMCP("p")
    await register_weldment_tools(mcp, a, {})
    t = {tool.name: tool.fn for tool in await mcp.list_tools()}
    opened = False
    try:
        assert (await a.create_part()).is_success
        opened = True
        assert (await t["create_3d_sketch"]({}))["status"] == "success"
        segs = []
        for s, e in (([0, 0, 0], [1000, 0, 0]), ([1000, 0, 0], [1000, 800, 0]), ([0, 0, 0], [0, 0, 600])):
            line = await t["add_3d_line"]({"start_mm": s, "end_mm": e})
            assert line["status"] == "success", line
            segs.append(line["data"]["segment_name"])
        assert (await a.exit_sketch()).is_success
        member = await t["add_structural_member"]({
            "sketch_name": "3DSketch1", "standard": "ansi inch", "profile_type": "pipe", "size": "1.5 sch 40",
            "groups": [{"segments": [s]} for s in segs]})
        p("member", member["status"], member.get("message"))
        assert member["status"] == "success", member
        assert (await a.create_sketch("Top Plane")).is_success
        assert (await a.add_rectangle(-50, -50, 50, 50)).is_success
        assert (await a.exit_sketch()).is_success
        r = await a.create_extrusion(ExtrusionParameters(depth=10, reverse_direction=True, merge_result=False))
        p("plate", r.status, r.error)
        p("material", (await a.set_material("Plain Carbon Steel")).status)
        if "split" in sys.argv:

            def mk(sess, a):
                mgr = sess.manager()
                mgr.CreateNewStudy3("Plate", 0, 0, S._out_int())
                mgr.ActiveStudy = int(mgr.StudyCount) - 1
                return "made"

            p("made study", a._sim("mk", lambda sess: mk(sess, a)).status)
        fn = plate_steps if "plate" in sys.argv else probe
        r = a._sim("probe_beam_mapping", lambda sess: fn(sess, a))
        p("probe", r.status, r.error)
    finally:
        if opened and a.currentModel is not None:
            from solidworks_mcp.adapters.solidworks import sheet_metal as sm

            m = a.currentModel
            sm._flag(a.swApp, "CloseDoc").CloseDoc(str(sm._flag(m, "GetTitle").GetTitle()))
        await a.disconnect()


if __name__ == "__main__":
    asyncio.run(main())
