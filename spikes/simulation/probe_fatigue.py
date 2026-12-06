r"""Probe: a fatigue study from a static one (add-fatigue-study).

    $env:PYTHONPATH = "src"
    .venv\Scripts\python.exe -u spikes\simulation\probe_fatigue.py

A 20 x 10 x 100 mm 7075-T6 (SN) bar on rollers at z = 0, x = 0 and y = 0,
50 kN normal on z = 100: sigma = F / A = 250 MPa (uniform). A static study is solved; a fatigue study
(``CreateNewStudy3(name, 7, 0, err)``, constant amplitude) gets an event
tied to it (``AddFatigueEventForConstantAmplitude``), its cycles and loading
type set, and is solved. The material's S-N curve source and curve are read,
then ``GetMinMaxFatigue`` for life, damage and load factor.

Hand: the library S-N curve passes 250 MPa at 1e5 cycles: life 1e5,
damage 50 000 / 1e5 = 0.5.
"""

# ruff: noqa: B023 - each lambda runs at once

from __future__ import annotations

import asyncio
import glob
import os

from solidworks_mcp.adapters.base import ExtrusionParameters
from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter
from solidworks_mcp.adapters.solidworks import simulation as sim
from solidworks_mcp.adapters.solidworks.com_utils import flag
from solidworks_mcp.adapters.solidworks.io import _sw_type_info


def p(*a):
    print(*a, flush=True)


def tryp(label, fn):
    try:
        got = fn()
        p(label, got)
        return got
    except Exception as exc:  # noqa: BLE001
        p(label, "raised", repr(exc)[:300])
        return None


def template():
    found = sorted(glob.glob(r"C:\ProgramData\SOLIDWORKS\SOLIDWORKS 20*\templates\Part.PRTDOT"))
    return found[-1] if found else None


async def main():
    a = PyWin32Adapter({})
    await a.connect()
    title = None
    try:
        assert (await a.create_part(template=template())).is_success
        model = _sw_type_info.flagged(a.currentModel, "IModelDoc2")
        flag(a, model, "GetTitle")
        title = model.GetTitle()
        assert (await a.create_sketch("Front")).is_success
        assert (await a.add_rectangle(0, 0, 20, 10)).is_success
        assert (await a.exit_sketch()).is_success
        assert (await a.create_extrusion(ExtrusionParameters(depth=100))).is_success
        assert (await a.set_material(os.environ.get("MAT", "7075-T6 (SN)"))).is_success
        assert (await a.create_study("Static")).is_success
        for pt in ([10, 5, 0], [0, 5, 50], [10, 0, 50]):
            r = await a.add_fixture([pt], "roller")
            p("roller", pt, r.is_success, r.error)
        r = await a.add_load([[10, 5, 100]], "force", 50000)
        p("load", r.is_success, r.error)
        r = await a.run_study()
        p("static run", r.is_success, r.error)
        r = await a.get_study_results()
        p("static vm", r.is_success, (r.data or {}).get("von_mises_mpa"))

        def fatigue(sess):
            mgr = sess.manager()
            err = sim._out_int()
            study = mgr.CreateNewStudy3("Fat", 7, 0, err)
            p("create fatigue", study is not None, sim._code(err))
            study = sess.flag(study, "RunAnalysis")
            p("AnalysisType", sess._try(lambda: study.AnalysisType))
            opts = sess._try(lambda: study.FatigueStudyOptions)
            sess.flag(opts, "AddFatigueEventForConstantAmplitude", "GetFatigueEvent", "GetInfiniteLifeSettings2")
            for n in ("ComputingAlternatingStressOption", "MeanStressCorrectionOption", "FatigueStrengthReductionFactor", "LoadingEventCount", "ConstantAmplitudeEventInteractionOption"):
                p(f"  opts.{n}", sess._try(lambda n=n: getattr(opts, n)))
            if os.environ.get("ALT"):
                tryp("  set alternating", lambda: setattr(opts, "ComputingAlternatingStressOption", int(os.environ["ALT"])))
                p("  alternating now", sess._try(lambda: opts.ComputingAlternatingStressOption))
            if os.environ.get("EARLY"):
                tryp("  early correction", lambda: setattr(opts, "MeanStressCorrectionOption", int(os.environ["EARLY"])))
            for step in (1, 0):
                err = sim._out_int()
                ev = sess._try(lambda: opts.AddFatigueEventForConstantAmplitude("Static", 1.0, step, err))
                p(f"add event step {step}", ev is not None, sim._code(err))
                if ev is not None:
                    break
            if ev is None:
                return None
            ev = sess.flag(ev, "FatigueEventBeginEdit", "FatigueEventEndEdit")
            for n in ("Name", "Cycles", "Cycles2", "LoadingType", "LoadingRatio"):
                p(f"  ev.{n}", sess._try(lambda n=n: getattr(ev, n)))
            tryp("  begin", lambda: ev.FatigueEventBeginEdit())
            tryp("  set cycles", lambda: setattr(ev, "Cycles", 50000))
            tryp("  set loading", lambda: setattr(ev, "LoadingType", int(os.environ.get("LOADING", "0"))))
            tryp("  end", lambda: ev.FatigueEventEndEdit())
            for n in ("Cycles", "Cycles2", "LoadingType"):
                p(f"  after ev.{n}", sess._try(lambda n=n: getattr(ev, n)))
            p("events", sess._try(lambda: opts.LoadingEventCount))
            if os.environ.get("CORRECTION"):
                tryp("  set correction", lambda: setattr(opts, "MeanStressCorrectionOption", int(os.environ["CORRECTION"])))
                pass
            if os.environ.get("KF"):
                tryp("  set Kf", lambda: setattr(opts, "FatigueStrengthReductionFactor", float(os.environ["KF"])))
                p("  Kf now", sess._try(lambda: opts.FatigueStrengthReductionFactor))
                p("  correction now", sess._try(lambda: opts.MeanStressCorrectionOption))
            got = sess._try(lambda: opts.GetFatigueEvent(0, sim._out_int()))
            p("GetFatigueEvent(0)", got is not None, sess._try(lambda: got.Name), sess._try(lambda: got.Cycles), sess._try(lambda: got.LoadingType))
            if got is not None:
                sess.flag(got, "GetStudyAssociationData")
                p("association", tryp("", lambda: got.GetStudyAssociationData(None, None, None)))
            if os.environ.get("NOMAT"):
                return run_and_read(sess, study)
            # material, in both studies
            for label, target in (("static", sess.study("Static")), ("fatigue", study)):
                for body in sess.solid_bodies(target):
                    sess.flag(body, "GetSolidBodyMaterial", "SetSolidBodyMaterial", "GetDefaultMaterial")
                    mat = tryp(label + " GetSolidBodyMaterial", lambda: body.GetSolidBodyMaterial())
                    p(label, "material", mat is not None, sess._try(lambda: mat.MaterialName))
                    if mat is None:
                        mat = sess._try(lambda: body.GetDefaultMaterial())
                        p(label, "default material", mat is not None, sess._try(lambda: mat.MaterialName))
                    if mat is None:
                        continue
                    sess.flag(mat, "GetFatigueSNCurve", "GetCarbonSteelCurve", "GetPropertyByName2")
                    for n in ("SNCurveSource", "SNCurveSlopeM", "SNCurveSpecificConstantB", "SNCurveEstimateCutoff", "Source"):
                        p(f"   mat.{n}", sess._try(lambda n=n: getattr(mat, n)))
                    p("   curve(0,-1)", sess._try(lambda: mat.GetFatigueSNCurve(0, -1.0)))
                    p("   carbon curve", sess._try(lambda: mat.GetCarbonSteelCurve()))
                    p("   EX", sess._try(lambda: mat.GetPropertyByName2(3, "EX", 0)))
                    if os.environ.get("SOURCE"):
                        tryp("   set source", lambda: setattr(mat, "SNCurveSource", int(os.environ["SOURCE"])))
                    p("   source now", sess._try(lambda: mat.SNCurveSource))
                    p("   curve now", sess._try(lambda: mat.GetFatigueSNCurve(0, -1.0)))
                    tryp("   SetSolidBodyMaterial", lambda: body.SetSolidBodyMaterial(mat))
                    again = sess._try(lambda: body.GetSolidBodyMaterial())
                    p("   reread source", sess._try(lambda: again.SNCurveSource))
            return run_and_read(sess, study)

        def run_and_read(sess, study):
            code = study.RunAnalysis()
            p("RunAnalysis", code)
            res = sess._try(lambda: study.Results)
            p("results", res is not None)
            if res is not None:
                sess.flag(res, "GetMinMaxFatigue")
                for comp in (0, 1, 2, 3):
                    err = sim._out_int()
                    p(f"GetMinMaxFatigue({comp})", sess._try(lambda: res.GetMinMaxFatigue(comp, err)), sim._code(err))
            return True

        r = a._sim("fatigue", fatigue)
        p("fatigue", r.is_success, r.error)
    finally:
        if title and not os.environ.get("KEEP"):
            p("close", title, a._attempt(lambda: a.swApp.CloseDoc(title), default="X"))


if __name__ == "__main__":
    asyncio.run(main())
