r"""Probe: frequency and buckling studies (add-frequency-buckling-studies, task 1.1).

One case per process, in process through ``PyWin32Adapter._sim``:

    $env:PYTHONPATH = "src"
    .venv\Scripts\python.exe -u spikes\simulation\probe_frequency_buckling.py <case>

Cases on a 20 x 20 x 400 mm Plain Carbon Steel bar along +X, the x = 0 face
fixed (hand values: f1 = f2 = 104.8 Hz; Euler factor 43.18 under 1000 N):

- ``bar-freq``: frequency study, 4 modes; also tries ``AddForce3`` on it;
- ``bar-buck``: buckling study, 1000 N compressive normal force on x = 400;
- ``bar-buck-tension``: the same load reversed (tension only);
- ``bar-buck-noload``: buckling study with no load.

Cases on a 1500 mm 1.5 sch 40 pipe along +X as a beam, on a fixed
100 x 100 x 10 mm plate behind x = 0 (hand: factor 29.7 under 1000 N, f1
20.4 Hz):

- ``pipe-buck``: a 60 x 60 x 10 mm block on the tip, 1000 N down the axis;
- ``pipe-freq``: no tip block, frequency study, 4 modes.

The study is created raw (``CreateNewStudy3`` with type 1 or 2), set up with
the adapter's own tools, meshed with ``mesh_study`` (which recalculates
beam joints first) and solved with a raw ``RunAnalysis``. The result calls
are printed as SOLIDWORKS returns them. The part is closed without saving.
A solve that shows a modal box blocks here: answer it in SOLIDWORKS.
"""

from __future__ import annotations

import asyncio
import sys
import time

from fastmcp import FastMCP

from solidworks_mcp.adapters.base import ExtrusionParameters
from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter
from solidworks_mcp.adapters.solidworks import simulation as S
from solidworks_mcp.tools.weldments import register_weldment_tools

CASES = (
    "bar-freq",
    "bar-freq-load",
    "bar-buck",
    "bar-buck-tension",
    "bar-buck-noload",
    "pipe-buck",
    "pipe-freq",
)
TYPES = {"freq": 1, "buck": 2}  # swsAnalysisStudyType_e
PIPE = {"standard": "ansi inch", "profile_type": "pipe", "size": "1.5 sch 40"}


def p(*a):
    print(*a, flush=True)


def template():
    import glob

    found = sorted(
        glob.glob(r"C:\ProgramData\SOLIDWORKS\SOLIDWORKS 20*\templates\Part.PRTDOT")
    )
    return found[-1] if found else None


async def build_bar(a):
    assert (await a.create_part(template=template())).is_success
    assert (await a.create_sketch("Right Plane")).is_success
    assert (await a.add_rectangle(-10, -10, 10, 10)).is_success
    assert (await a.exit_sketch()).is_success
    r = await a.create_extrusion(ExtrusionParameters(depth=400))
    assert r.is_success, r.error
    return [[0.0, 0.0, 0.0]], [[400.0, 0.0, 0.0]]


async def build_pipe(a, tip_block):
    mcp = FastMCP("p")
    await register_weldment_tools(mcp, a, {})
    t = {tool.name: tool.fn for tool in await mcp.list_tools()}
    assert (await a.create_part(template=template())).is_success
    assert (await t["create_3d_sketch"]({}))["status"] == "success"
    line = await t["add_3d_line"]({"start_mm": [0, 0, 0], "end_mm": [1500, 0, 0]})
    assert line["status"] == "success", line
    assert (await a.exit_sketch()).is_success
    member = await t["add_structural_member"](
        {
            "sketch_name": "3DSketch1",
            **PIPE,
            "groups": [{"segments": [line["data"]["segment_name"]]}],
        }
    )
    assert member["status"] == "success", member
    assert (await a.create_sketch("Right Plane")).is_success
    assert (await a.add_rectangle(-50, -50, 50, 50)).is_success
    assert (await a.exit_sketch()).is_success
    r = await a.create_extrusion(
        ExtrusionParameters(depth=10, reverse_direction=True, merge_result=False)
    )
    assert r.is_success, r.error
    if tip_block:
        pl = await a.create_reference_plane("Right Plane", offset=1500)
        assert pl.is_success, pl.error
        assert (await a.create_sketch(pl.data["name"])).is_success
        assert (await a.add_rectangle(-30, -30, 30, 30)).is_success
        assert (await a.exit_sketch()).is_success
        r = await a.create_extrusion(ExtrusionParameters(depth=10, merge_result=False))
        assert r.is_success, r.error
    return [[-10.0, 0.0, 0.0]], [[1510.0, 0.0, 0.0]]


def create(a, name, kind, modes):
    def fn(sess):
        model = sess.flag(a.currentModel, "ForceRebuild3")
        model.ForceRebuild3(False)
        mgr = sess.manager()
        err = S._out_int()
        st = mgr.CreateNewStudy3(name, TYPES[kind], 0, err)
        out = {"created": st is not None, "err": S._code(err)}
        if st is None:
            return out
        mgr.ActiveStudy = int(mgr.StudyCount) - 1
        out["analysis_type"] = sess._try(lambda: st.AnalysisType, "X")
        if kind == "freq":
            opts = st.FrequencyStudyOptions
            out["defaults"] = {
                k: sess._try(lambda k=k: getattr(opts, k), "X")
                for k in (
                    "NoOfFrequencies",
                    "Options",
                    "UpperBoundFrequency",
                    "UseSoftSpring",
                    "SolverType",
                )
            }
            out["set"] = sess._try(
                lambda: setattr(opts, "NoOfFrequencies", modes) or "ok", "X"
            )
            out["opts_set"] = sess._try(
                lambda: setattr(opts, "Options", 0) or "ok", "X"
            )
            out["readback"] = sess._try(
                lambda: st.FrequencyStudyOptions.NoOfFrequencies, "X"
            )
        else:
            opts = st.BucklingStudyOptions
            out["defaults"] = {
                k: sess._try(lambda k=k: getattr(opts, k), "X")
                for k in ("BucklingModes", "UseSoftSpring", "SolverType")
            }
            out["set"] = sess._try(
                lambda: setattr(opts, "BucklingModes", modes) or "ok", "X"
            )
            out["readback"] = sess._try(
                lambda: st.BucklingStudyOptions.BucklingModes, "X"
            )
        out["beams"] = sess._try(lambda: int(st.BeamManager.BeamCount), "X")
        return out

    r = a._sim("probe_create", fn)
    return r.data if r.is_success else r.error


def types(a, label):
    """AnalysisType read raw through every route, exceptions shown."""

    def fn(sess):
        out = {}
        mgr = sess.manager()
        for i, st in sess.studies():
            for key in ("AnalysisType", "Name"):
                try:
                    out[f"studies[{i}].{key}"] = getattr(st, key)
                except Exception as exc:  # noqa: BLE001 - a probe reports every failure
                    out[f"studies[{i}].{key}"] = f"raised {exc!r}"[:200]
            try:
                raw = mgr.GetStudy(i)
                out[f"GetStudy({i}).AnalysisType"] = raw.AnalysisType
                out[f"GetStudy({i}) is"] = type(raw).__name__
            except Exception as exc:  # noqa: BLE001
                out[f"GetStudy({i})"] = f"raised {exc!r}"[:200]
        return out

    r = a._sim("probe_types", fn)
    p(f"types {label}", r.data if r.is_success else r.error)


def solve(a, name):
    def fn(sess):
        st = sess.flag(sess.study(name), "RunAnalysis")
        t0 = time.perf_counter()
        code = st.RunAnalysis()
        return {"code": code, "seconds": round(time.perf_counter() - t0, 2)}

    r = a._sim("probe_run", fn)
    return r.data if r.is_success else r.error


def results(a, name):
    def fn(sess):
        st = sess.study(name)
        res = sess._try(lambda: st.Results)
        if res is None:
            return "no results"
        sess.flag(
            res,
            "GetResonantFrequencies",
            "GetMassParticipation",
            "GetBucklingLoadFactors",
            "GetMinMaxDisplacement",
            "GetMaximumAvailableSteps",
        )
        null = S._variant("dispatch", None)
        out = {}
        for key, call in (
            ("resonant", lambda: res.GetResonantFrequencies(S._out_int())),
            ("mass_participation", lambda: res.GetMassParticipation(S._out_int())),
            ("buckling", lambda: res.GetBucklingLoadFactors(S._out_int())),
            ("steps", lambda: res.GetMaximumAvailableSteps()),
            (
                "ures_mode1",
                lambda: res.GetMinMaxDisplacement(3, 1, null, 0, S._out_int()),
            ),
            (
                "ures_mode2",
                lambda: res.GetMinMaxDisplacement(3, 2, null, 0, S._out_int()),
            ),
        ):
            try:
                out[key] = call()
            except Exception as exc:  # noqa: BLE001 - a probe reports every failure
                out[key] = f"raised {exc!r}"[:300]
        mesh = st.Mesh
        out["mesh"] = (
            sess._try(lambda: mesh.NodeCount),
            sess._try(lambda: mesh.ElementCount),
        )
        return out

    r = a._sim("probe_results", fn)
    return r.data if r.is_success else r.error


def raw_force(a, name, faces):
    """AddForce3 on the study (normal force on the face), as the adapter does."""

    def fn(sess):
        st = sess.study(name)
        lbc = sess.flag(st.LoadsAndRestraintsManager, "AddForce3")
        found, _ = sess.resolve_faces(faces)
        v = S._variant
        err = S._out_int()
        f = lbc.AddForce3(
            1,
            0,
            -1,
            0,
            0,
            0,
            v("doubles", []),
            v("doubles", []),
            False,
            False,
            0,
            0,
            0,
            1000.0,
            v("doubles", [1.0] * 6),
            False,
            False,
            v("entities", found),
            v("dispatch", None),
            False,
            err,
        )
        return {"force": f is not None, "err": S._code(err)}

    r = a._sim("probe_force", fn)
    return r.data if r.is_success else r.error


async def main(case):
    a = PyWin32Adapter({})
    await a.connect()
    opened = False
    try:
        kind = "freq" if "freq" in case else "buck"
        if case.startswith("bar"):
            fixed, free = await build_bar(a)
        else:
            fixed, free = await build_pipe(a, tip_block=kind == "buck")
        opened = True
        p("material", (await a.set_material("Plain Carbon Steel")).status)
        mass = await a.get_mass_properties()
        p("mass kg", mass.data.mass if mass.is_success else mass.error)
        name = f"Probe {case}"
        modes = 4 if kind == "freq" else 3
        p("create", create(a, name, kind, modes))
        types(a, "after create")
        # Not set_study_material: on an empty study it re-creates the study
        # as static (found 2026-12-02). The study inherits the part's material.
        fx = await a.add_fixture(fixed, "fixed", study=name)
        p("fixture", fx.status, fx.error)
        types(a, "after fixture")
        if case == "bar-freq-load":
            p("raw force on frequency", raw_force(a, name, free))
        elif kind == "buck" and case != "bar-buck-noload":
            if case.startswith("pipe"):
                # A normal force on the tip block gave err 16; along Right
                # Plane (reversed: -X, down the axis) as the phase 3 axial test.
                ld = await a.add_load(
                    free,
                    "force",
                    1000.0,
                    direction="Right Plane",
                    reverse=True,
                    study=name,
                )
            else:
                ld = await a.add_load(
                    free, "force", 1000.0, reverse=case.endswith("tension"), study=name
                )
            p(
                "load",
                ld.status,
                ld.error,
                (ld.data or {}).get("direction") if ld.is_success else "",
            )
        ms = await a.mesh_study(study=name)
        p("mesh", ms.status, ms.error, ms.data if ms.is_success else "")
        types(a, "after mesh")
        p("run", solve(a, name))
        types(a, "after run")
        p("results", results(a, name))
        lst = await a.list_studies()
        p("listed", lst.data if lst.is_success else lst.error)
    finally:
        if opened:
            p("close", (await a.close_model(save=False)).status)
        await a.disconnect()


if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in CASES:
        sys.exit(f"usage: probe_frequency_buckling.py {{{'|'.join(CASES)}}}")
    asyncio.run(main(sys.argv[1]))
