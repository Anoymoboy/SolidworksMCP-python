r"""Probe: a Flow Simulation internal-flow project through the documented API.

    $env:PYTHONPATH = "src"
    .venv\Scripts\python.exe -u spikes\simulation\probe_flow.py <folder>

A closed pipe, revolved about the y axis: bore 10 mm, 200 mm long (y = 0 to
200), wall to r = 15, 5 mm caps. Saved into <folder> (Flow Simulation keeps
its project next to the part). Then, through ``NIKCommonApi2.BaseApiObject``
(``LoadProductAPI2("Flow Simulation", "2025")``, ``Attach2RunningObject``):

- ``ModelDoc.CreateProjectFromTemplate(internal_water.fwp, name)``;
- an inlet velocity of 0.01 m/s on the inner face of the y = 0 cap and an
  environment pressure on the inner face of the y = 200 cap (faces selected
  in SOLIDWORKS, ``UpdateReferenciesFromSelection``);
- surface goals: average static pressure on both caps, volume flow at the
  outlet;
- ``Solve2`` and the goals read back.

Hand: laminar (Re ~ 100), dp = 32 mu L V / D^2 = 0.64 Pa fully developed,
about 0.70 Pa with the entrance; outlet volume flow V pi D^2 / 4 = 7.854e-7
m^3/s. Only the probe's part is closed.
"""

# ruff: noqa: B023 - each lambda runs at once

from __future__ import annotations

import asyncio
import glob
import os
import sys
import time
import types

import win32com.client as w32

from solidworks_mcp.adapters.base import RevolveParameters
from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter
from solidworks_mcp.adapters.solidworks.com_utils import flag
from solidworks_mcp.adapters.solidworks.io import _sw_type_info
from solidworks_mcp.adapters.solidworks.part_features import resolve_faces
from solidworks_mcp.adapters.solidworks.sketch_edits import _null

TEMPLATE = r"C:\ProgramData\COSMOS Applications\Flow Simulation 2025\template\internal_water.fwp"
BC, SG = 2, 12
BC_TYPE, INLET_VELOCITY, ENV_PRESSURE = 41, 2, 11
P_VELOCITY, P_ENV_PRESSURE = 19, 9
G_STATIC, G_VOLUME_FLOW = 3, 17
AVERAGE = 2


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
        p(label, "raised", repr(exc)[:400])
        return None


def call(obj, name, *args):
    attr = getattr(obj, name)
    return attr(*args) if isinstance(attr, types.MethodType) else attr


def params(feature, label):
    pf = tryp(f"{label} IParametrizedFeature", lambda: feature.GetInterface("IParametrizedFeature"))
    if pf is None:
        return {}
    en = tryp(f"{label} EnumParameters", lambda: call(pf, "EnumParameters"))
    out = {}
    if en is None:
        return out
    tryp("reset", lambda: en.Reset())
    for _ in range(80):
        par = tryp("next", lambda: en.Next())
        if par is None:
            break
        kind = tryp("  type", lambda: call(par, "Type"))
        out[kind] = par
        tryp("    value", lambda: call(par, "Value"))
        tryp("    long", lambda: call(par, "LongValue"))
    return out


def select(a, point_mm):
    faces = resolve_faces(a, [point_mm])
    model = _sw_type_info.flagged(a.currentModel, "IModelDoc2")
    flag(a, model, "ClearSelection2")
    model.ClearSelection2(True)
    ent = _sw_type_info.flagged(faces[0], "IEntity")
    flag(a, ent, "Select4")
    p("select", point_mm, ent.Select4(False, _null()))


def add_feature(fda, kind, label, a, point_mm, setup):
    feat = tryp(f"{label} CreateTemporaryFeature", lambda: fda.CreateTemporaryFeature(kind))
    if feat is None:
        return None
    pars = params(feat, label)
    setup(feat, pars)
    select(a, point_mm)
    topo = tryp(f"{label} ITopologyBasedFeature", lambda: feat.GetInterface("ITopologyBasedFeature"))
    if topo is not None:
        got = tryp(f"{label} UpdateReferenciesFromSelection(1)", lambda: topo.UpdateReferenciesFromSelection(1))
        if not got:
            tryp(f"{label} UpdateReferenciesFromSelection(0)", lambda: topo.UpdateReferenciesFromSelection(0))
        tryp(f"{label} references", lambda: call(topo, "GetReferencesNames"))
    tryp(f"{label} AddTemporaryFeature", lambda: fda.AddTemporaryFeature(feat))
    tryp(f"{label} name", lambda: call(feat, "Name"))
    return feat


async def main(folder):
    os.makedirs(folder, exist_ok=True)
    a = PyWin32Adapter({})
    await a.connect()
    title = None
    try:
        assert (await a.create_part(template=template())).is_success
        model = _sw_type_info.flagged(a.currentModel, "IModelDoc2")
        flag(a, model, "GetTitle")
        title = model.GetTitle()
        assert (await a.create_sketch("Front")).is_success
        assert (await a.add_centerline(0, -20, 0, 220)).is_success
        pts = [(0, -5), (15, -5), (15, 205), (0, 205), (0, 200), (5, 200), (5, 0), (0, 0)]
        for (x1, y1), (x2, y2) in zip(pts, pts[1:] + pts[:1]):
            assert (await a.add_line(x1, y1, x2, y2)).is_success
        assert (await a.exit_sketch()).is_success
        r = await a.create_revolve(RevolveParameters(angle=360))
        p("revolve", r.is_success, r.error)
        path = os.path.join(folder, "flow_pipe.SLDPRT")
        r = await a.save_file(path)
        p("save", r.is_success, r.error, path)
        title = model.GetTitle()

        fw = tryp("FloWorks.App", lambda: a.swApp.GetAddInObject("FloWorks.App"))
        if fw is not None:
            tryp("SetSilent", lambda: (flag(a, fw, "SetSilent"), fw.SetSilent()))
        base = w32.Dispatch("NIKCommonApi2.BaseApiObject")
        nca = base
        if hasattr(base, "LoadNIKCommonApiLibrary"):
            nca = tryp("LoadNIKCommonApiLibrary", lambda: call(base, "LoadNIKCommonApiLibrary")) or base
        tryp("LoadProductAPI2", lambda: nca.LoadProductAPI2("Flow Simulation", "2025"))
        ia = tryp("Attach2RunningObject", lambda: call(nca, "Attach2RunningObject"))
        md = tryp("ActiveDocument", lambda: call(ia, "ActiveDocument"))
        tryp("doc name", lambda: call(md, "Name"))
        fda = tryp("CreateProjectFromTemplate", lambda: md.CreateProjectFromTemplate(TEMPLATE, "Pipe"))
        tryp("project names", lambda: call(md, "GetProjectNames"))
        if fda is None:
            mc = tryp("ActiveConfiguration", lambda: call(md, "ActiveConfiguration"))
            fda = tryp("GetFluidDynamicAnalysisProject", lambda: call(mc, "GetFluidDynamicAnalysisProject"))
        if fda is None:
            return
        tryp("fda name", lambda: call(fda, "Name"))

        def inlet(feat, pars):
            if BC_TYPE in pars:
                tryp("set type inlet velocity", lambda: pars[BC_TYPE].SetLongValue(INLET_VELOCITY))
            pars2 = params(feat, "inlet after type")
            if P_VELOCITY in pars2:
                tryp("set velocity", lambda: pars2[P_VELOCITY].SetValue(0.01))
                tryp("velocity now", lambda: pars2[P_VELOCITY].Value)

        def outlet(feat, pars):
            if BC_TYPE in pars:
                tryp("set type env pressure", lambda: pars[BC_TYPE].SetLongValue(ENV_PRESSURE))
            pars2 = params(feat, "outlet after type")
            if P_ENV_PRESSURE in pars2:
                tryp("env pressure now", lambda: pars2[P_ENV_PRESSURE].Value)

        def goal(parameter):
            def setup(feat, pars):
                g = tryp("IParameterGoal", lambda: feat.GetInterface("IParameterGoal"))
                if g is not None:
                    tryp("SetParameter", lambda: g.SetParameter(parameter))
                    tryp("SetValueToCalculate", lambda: g.SetValueToCalculate(AVERAGE))
            return setup

        add_feature(fda, BC, "inlet", a, [2, 0, 1], inlet)
        add_feature(fda, BC, "outlet", a, [2, 200, 1], outlet)
        add_feature(fda, SG, "goal p in", a, [2, 0, 1], goal(G_STATIC))
        add_feature(fda, SG, "goal p out", a, [2, 200, 1], goal(G_STATIC))
        add_feature(fda, SG, "goal q out", a, [2, 200, 1], goal(G_VOLUME_FLOW))

        ef = tryp("EnumFeatures", lambda: call(fda, "EnumFeatures"))
        if ef is not None:
            tryp("reset", lambda: ef.Reset())
            for _ in range(40):
                f = tryp("feature", lambda: ef.Next())
                if f is None:
                    break
                tryp("  name", lambda: call(f, "Name"))
                tryp("  type", lambda: call(f, "Type"))

        tryp("md Save", lambda: call(md, "Save"))
        tryp("md Rebuild", lambda: md.Rebuild(True, True, False, True, False))
        tryp("GetLastRebuildError", lambda: call(fda, "GetLastRebuildError"))
        cds = tryp("ComputationalDomainSettings", lambda: call(fda, "ComputationalDomainSettings"))
        if cds is not None:
            params(cds, "domain")
        t0 = time.time()
        tryp("Solve2", lambda: fda.Solve2(True, True, True, False))
        p("solve seconds", round(time.time() - t0, 1))
        rh = tryp("CreateResultHandler", lambda: call(fda, "CreateResultHandler"))
        if rh is not None:
            tryp("LoadLastResults", lambda: rh.LoadLastResults())
            gr = tryp("GetGoalsCalculationResults2", lambda: call(rh, "GetGoalsCalculationResults2"))
            en = tryp("GetGoalsEnum", lambda: call(gr, "GetGoalsEnum")) if gr is not None else None
            if en is not None:
                tryp("reset", lambda: en.Reset())
                for _ in range(20):
                    g = tryp("goal", lambda: en.Next())
                    if g is None:
                        break
                    tryp("  name", lambda: call(g, "GetGoalName"))
                    tryp("  value", lambda: call(g, "GetLastCalculatedValue"))
    finally:
        if title and not os.environ.get("KEEP"):
            p("close", title, a._attempt(lambda: a.swApp.CloseDoc(title), default="X"))


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1]))
