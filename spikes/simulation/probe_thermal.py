r"""Probe: a steady-state thermal study (add-thermal-study, task 1.1).

    $env:PYTHONPATH = "src"
    .venv\Scripts\python.exe -u spikes\simulation\probe_thermal.py <case>

A 20 x 10 x 100 mm bar (Front Plane rectangle, extruded 100 mm along z) in
Plain Carbon Steel. Cases:

- power: 0 degC on the z = 0 end, 10 W into the z = 100 end, sides
  insulated. Hand: T_max = P L / (k A) = 10 * 0.1 / (k * 2e-4).
- convection: 100 degC on the z = 0 end, convection h = 25 W/m2K at 20 degC
  on the z = 100 end face only.

Each load is read back; the study solved; GetMinMaxThermal read in Celsius;
the thermal options and the material's conductivity read. Only the probe's
part is closed, without saving.
"""

# ruff: noqa: B023 - each lambda runs at once

from __future__ import annotations

import asyncio
import glob
import sys

from solidworks_mcp.adapters.base import ExtrusionParameters
from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter
from solidworks_mcp.adapters.solidworks import simulation as sim
from solidworks_mcp.adapters.solidworks.com_utils import flag
from solidworks_mcp.adapters.solidworks.io import _sw_type_info

CASES = ("power", "convection")


def p(*a):
    print(*a, flush=True)


def template():
    found = sorted(glob.glob(r"C:\ProgramData\SOLIDWORKS\SOLIDWORKS 20*\templates\Part.PRTDOT"))
    return found[-1] if found else None


def tryp(label, fn):
    try:
        got = fn()
        p(label, got)
        return got
    except Exception as exc:  # noqa: BLE001
        p(label, "raised", repr(exc)[:300])
        return None


async def main(case):
    sim.STUDY_TYPES = (*sim.STUDY_TYPES, "thermal")
    sim.ANALYSIS_TYPE_CODES["thermal"] = 3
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
        r = await a.set_material("Plain Carbon Steel")
        p("material", r.is_success, r.error)
        r = await a.create_study("Heat", "thermal")
        p("create_study thermal", r.is_success, r.error, r.data)
        r = await a.set_study_material("Plain Carbon Steel")
        p("set_study_material", r.is_success, r.error)

        def thermal(sess):
            target = sess.study(None)
            p("AnalysisType", sess._try(lambda: target.AnalysisType))
            opts = sess._try(lambda: target.ThermalStudyOptions)
            for n in ("SolutionType", "SolverType"):
                p(f"  options.{n}", sess._try(lambda n=n: getattr(opts, n)))
            lbc = sess.flag(target.LoadsAndRestraintsManager, "AddTemperature", "AddHeatPower", "AddConvection")
            cold, _ = sess.resolve_faces([[10.0, 5.0, 0.0]])
            hot, _ = sess.resolve_faces([[10.0, 5.0, 100.0]])
            err = sim._out_int()
            t = lbc.AddTemperature(sim._variant("entities", cold), err)
            p("AddTemperature", t is not None, sim._code(err))
            t = sess.flag(t, "TemperatureBeginEdit", "TemperatureEndEdit")
            p("  temperature unit/value before", sess._try(lambda: t.Unit), sess._try(lambda: t.TemperatureValue))
            tryp("  BeginEdit", lambda: t.TemperatureBeginEdit())
            t.Unit = 2
            t.TemperatureValue = 0.0 if case == "power" else 100.0
            tryp("  EndEdit", lambda: t.TemperatureEndEdit())
            p("  temperature unit/value after", sess._try(lambda: t.Unit), sess._try(lambda: t.TemperatureValue))
            err = sim._out_int()
            if case == "power":
                h = lbc.AddHeatPower(sim._variant("entities", hot), err)
                p("AddHeatPower", h is not None, sim._code(err))
                h = sess.flag(h, "HeatPowerBeginEdit", "HeatPowerEndEdit")
                p("  power unit/value before", sess._try(lambda: h.Unit), sess._try(lambda: h.HPValue))
                tryp("  BeginEdit", lambda: h.HeatPowerBeginEdit())
                h.HPValue = 10.0
                tryp("  EndEdit", lambda: h.HeatPowerEndEdit())
                p("  power unit/value after", sess._try(lambda: h.Unit), sess._try(lambda: h.HPValue))
            else:
                c = lbc.AddConvection(sim._variant("entities", hot), err)
                p("AddConvection", c is not None, sim._code(err))
                c = sess.flag(c, "ConvectionBeginEdit", "ConvectionEndEdit")
                p("  conv unit/h/T before", sess._try(lambda: c.Unit), sess._try(lambda: c.ConvectionCoefficient), sess._try(lambda: c.BulkAmbientTemperature))
                tryp("  BeginEdit", lambda: c.ConvectionBeginEdit())
                c.ConvectionCoefficient = 25.0
                c.BulkAmbientTemperature = 293.15
                tryp("  EndEdit", lambda: c.ConvectionEndEdit())
                p("  conv unit/h/T after", sess._try(lambda: c.Unit), sess._try(lambda: c.ConvectionCoefficient), sess._try(lambda: c.BulkAmbientTemperature))
            p("counts", sess.counts(target))
            return target.Name

        r = a._sim("probe", thermal)
        p("loads", r.is_success, r.error)

        def solve(sess):
            target = sess.study(None)
            sim._mesh(sess, target, "high", None)
            code = target.RunAnalysis()
            p("RunAnalysis", code)
            res = sess.flag(target.Results, "GetMinMaxThermal", "GetThermalValuesAtPoints")
            for step in (1, -1, 2):
                err = sim._out_int()
                got = sess._try(lambda: res.GetMinMaxThermal(0, step, sim._variant("dispatch", None), 2, err))
                p(f"GetMinMaxThermal(TEMP, step {step}, Celsius)", got, sim._code(err))
            err = sim._out_int()
            got = sess._try(lambda: res.GetMinMaxThermal(8, 1, sim._variant("dispatch", None), 0, err))
            p("GetMinMaxThermal(HFLUXN, step 1, units 0)", got, sim._code(err))
            p("results steps?", sess._try(lambda: res.GetMaximumAvailableSteps()), sess._try(lambda: res.ActiveStep))
            return True

        r = a._sim("solve", solve)
        p("solve", r.is_success, r.error)
    finally:
        if title:
            p("close", title, a._attempt(lambda: a.swApp.CloseDoc(title), default="X"))
        await a.disconnect()


if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in CASES:
        sys.exit(f"usage: probe_thermal.py {{{'|'.join(CASES)}}}")
    asyncio.run(main(sys.argv[1]))
