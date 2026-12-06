r"""Probe: a transient thermal study (add-transient-thermal).

    $env:PYTHONPATH = "src"
    .venv\Scripts\python.exe -u spikes\simulation\probe_thermal_transient.py

A 20 x 10 x 100 mm Plain Carbon Steel bar starts at 100 degC and cools by
convection h = 25 W/m^2.K to 20 degC on all six faces. The members of
``ThermalStudyOptions`` and of a temperature load are listed from their type
info, the study switched to transient (1000 s in 50 s steps), an initial
temperature looked for, solved, and every step's temperature read.

Hand (lumped, Bi = h (V/A) / k = 0.0018): tau = rho c V / (h A) with V =
2e-5 m^3, A = 6.4e-3 m^2: 7800 * 440 * 2e-5 / (25 * 6.4e-3) = 429 s;
T(t) = 20 + 80 exp(-t / tau): 49.4 degC at 429 s, 29.7 at 1000 s.
"""

# ruff: noqa: B023 - each lambda runs at once

from __future__ import annotations

import asyncio
import glob
import os

import pythoncom

from solidworks_mcp.adapters.base import ExtrusionParameters
from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter
from solidworks_mcp.adapters.solidworks import simulation as sim
from solidworks_mcp.adapters.solidworks.com_utils import flag
from solidworks_mcp.adapters.solidworks.io import _sw_type_info

FACES = [
    [10, 5, 0], [10, 5, 100], [0, 5, 50], [20, 5, 50], [10, 0, 50], [10, 10, 50],
]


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


def members(label, obj):
    try:
        info = obj._oleobj_.GetTypeInfo()
        attr = info.GetTypeAttr()
        p(label, info.GetDocumentation(-1)[0])
        names = set()
        for i in range(attr.cFuncs):
            fd = info.GetFuncDesc(i)
            names.add((info.GetNames(fd.memid)[0], fd.invkind))
        for name, kind in sorted(names):
            p("   ", name, {1: "method", 2: "get", 4: "put", 8: "putref"}.get(kind, kind))
    except Exception as exc:  # noqa: BLE001
        p(label, "no type info", repr(exc)[:200])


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
        assert (await a.set_material("Plain Carbon Steel")).is_success
        p("study", (await a.create_study("Cool", "thermal")).is_success)
        p("material", (await a.set_study_material("Plain Carbon Steel")).is_success)
        r = await a.add_thermal_load(FACES, "convection", 25, ambient_c=20)
        p("convection", r.is_success, r.error)

        def setup(sess):
            target = sess.study(None)
            members("study", target)
            opts = sess._try(lambda: target.ThermalStudyOptions)
            members("options", opts)
            for n in ("SolutionType", "TotalTime", "TimeIncrement", "SolverType"):
                p(f"  {n}", sess._try(lambda n=n: getattr(opts, n)))
            if os.environ.get("NOSET"):
                return
            tryp("set SolutionType 0", lambda: setattr(opts, "SolutionType", 0))
            tryp("set TotalTime", lambda: setattr(opts, "TotalTime", 1000.0))
            tryp("set TimeIncrement", lambda: setattr(opts, "TimeIncrement", 50.0))
            for n in ("SolutionType", "TotalTime", "TimeIncrement"):
                p(f"  now {n}", sess._try(lambda n=n: getattr(opts, n)))
            lbc = sess.flag(target.LoadsAndRestraintsManager, "AddTemperature")
            members("lbc", lbc)
            body = sess._try(lambda: _sw_type_info.flagged(a.currentModel, "IPartDoc").GetBodies2(0, False)[0])
            err = sim._out_int()
            t = lbc.AddTemperature(sim._variant("entities", [body]), err)
            p("AddTemperature(body)", t is not None, sim._code(err))
            if t is not None:
                members("temperature", t)
                t = sess.flag(t, "TemperatureBeginEdit", "TemperatureEndEdit")
                for n in ("TemperatureType", "Type", "InitialTemperature", "Unit", "TemperatureValue"):
                    p(f"  t.{n}", sess._try(lambda n=n: getattr(t, n)))
                tryp("  BeginEdit", lambda: t.TemperatureBeginEdit())
                t.Unit = 2
                t.TemperatureValue = 100.0
                tryp("  set TemperatureType 0 (initial)", lambda: setattr(t, "TemperatureType", 0))
                tryp("  EndEdit", lambda: t.TemperatureEndEdit())
                for n in ("TemperatureType", "Type", "InitialTemperature", "TemperatureValue"):
                    p(f"  after t.{n}", sess._try(lambda n=n: getattr(t, n)))
            return True

        r = a._sim("setup", setup)
        p("setup", r.is_success, r.error)

        def solve(sess):
            target = sess.study(None)
            sim._mesh(sess, target, "high", None)
            p("RunAnalysis", target.RunAnalysis())
            res = sess.flag(target.Results, "GetMinMaxThermal", "GetMaximumAvailableSteps")
            p("steps", sess._try(lambda: res.GetMaximumAvailableSteps()))
            for flag_ in (False, True):
                err = sim._out_int()
                p("times", flag_, sess._try(lambda: res.GetTimeOrFrequencyAtEachStep2(flag_, err)), sim._code(err))
            for step in range(0, 23):
                err = sim._out_int()
                got = sess._try(lambda: res.GetMinMaxThermal(0, step, sim._variant("dispatch", None), 2, err))
                p(f"step {step}", got, sim._code(err))
            return True

        r = a._sim("solve", solve)
        p("solve", r.is_success, r.error)
    finally:
        if title and not os.environ.get("KEEP"):
            p("close", title, a._attempt(lambda: a.swApp.CloseDoc(title), default="X"))
        pythoncom.CoUninitialize


if __name__ == "__main__":
    asyncio.run(main())
