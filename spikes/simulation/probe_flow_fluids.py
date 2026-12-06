r"""Probe: the project fluid, a volume goal, and results anywhere (Flow Simulation).

    $env:PYTHONPATH = "src"
    .venv\Scripts\python.exe -u spikes\simulation\probe_flow_fluids.py <folder>

The pipe of ``probe_flow.py`` (bore 10 mm, y = 0 to 200 mm, end caps),
saved into <folder>, a project made with the new tools. Then:

- the global initial conditions' parameters: fluid type (64) and the
  substances (65, each ``IFluidSubstanceDependedParameter`` with its
  engineering-database path), switched from water to air;
- a volume goal (feature 13) on the fluid, by selection or by body;
- solved at 0.1 m/s air in, environment pressure out. Hand: Re ~ 67,
  dp = 32 mu L V / D^2 = 0.115 Pa (+ entrance 1.25 rho V^2 / 2 = 0.0075);
- ``FDAResultHandler.GetParameterMinMax4`` / ``GetLocationofParameterMaximum4``
  for velocity (5) and pressure (0); ``CreateParametersEvaluatorAtPoint``
  and ``Evaluate4`` on the axis at y = 150 mm: developed laminar flow gives
  twice the mean, 0.2 m/s.
"""

# ruff: noqa: B023 - each lambda runs at once

from __future__ import annotations

import asyncio
import glob
import os
import sys

from solidworks_mcp.adapters.base import RevolveParameters
from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter
from solidworks_mcp.adapters.solidworks import flow_simulation as fs
from solidworks_mcp.adapters.solidworks.com_utils import flag
from solidworks_mcp.adapters.solidworks.io import _sw_type_info

call = fs.call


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


def dump(sess, feature, label):
    params = sess.parameters(feature)
    p(label, "types", sorted(params))
    subs = []
    for kind, par in params.items():
        p("  ", kind, tryp("    value", lambda: call(par, "Value")), tryp("    long", lambda: call(par, "LongValue")))
    # several parameters may share type 65: enumerate them all
    pf = feature.GetInterface("IParametrizedFeature")
    en = call(pf, "EnumParameters")
    call(en, "Reset")
    while True:
        par = call(en, "Next")
        if par is None:
            break
        if int(call(par, "Type")) == 65:
            sub = tryp("  substance iface", lambda: par.GetInterface("IFluidSubstanceDependedParameter"))
            path = tryp("  substance path", lambda: call(sub, "GetPathToFluidSubstance")) if sub else None
            tryp("  bool", lambda: call(par, "BoolValue"))
            subs.append((path, par))
    return params, subs


async def main(folder):
    os.makedirs(folder, exist_ok=True)
    a = PyWin32Adapter({})
    await a.connect()
    title = None
    try:
        assert (await a.create_part(template=template())).is_success
        model = _sw_type_info.flagged(a.currentModel, "IModelDoc2")
        flag(a, model, "GetTitle")
        assert (await a.create_sketch("Front")).is_success
        assert (await a.add_centerline(0, -20, 0, 220)).is_success
        pts = [(0, -5), (15, -5), (15, 205), (0, 205), (0, 200), (5, 200), (5, 0), (0, 0)]
        for (x1, y1), (x2, y2) in zip(pts, pts[1:] + pts[:1]):
            assert (await a.add_line(x1, y1, x2, y2)).is_success
        assert (await a.exit_sketch()).is_success
        assert (await a.create_revolve(RevolveParameters(angle=360))).is_success
        assert (await a.save_file(os.path.join(folder, "flow_air.SLDPRT"))).is_success
        title = model.GetTitle()
        p("project", (await a.create_flow_project("Air")).data)

        sess = fs.FlowSession(a)
        project = sess.project(None)
        gic = tryp("GlobalInitialConditions", lambda: call(project, "GlobalInitialConditions"))
        params, subs = dump(sess, gic, "initial")
        for path, par in subs:
            want = path is not None and "air" in str(path).casefold().split("\\")[-1]
            tryp(f"SetBoolValue {path} {want}", lambda: par.SetBoolValue(want))
        if 64 in params:
            tryp("fluid type now", lambda: call(params[64], "LongValue"))
        sub = project.CreateTemporaryFeature(11)
        sub_params, sub_subs = dump(sess, sub, "fluid subdomain")
        p("subdomain substances", [path for path, _ in sub_subs])

        p("inlet", (await a.add_flow_boundary([[2, 0, 1]], "inlet_velocity", 0.1)).data)
        p("outlet", (await a.add_flow_boundary([[2, 200, 1]], "environment_pressure", 101325)).data)
        p("goal in", (await a.add_flow_goal([[2, 0, 1]], "static_pressure")).data)
        p("goal out", (await a.add_flow_goal([[2, 200, 1]], "static_pressure")).data)

        vg = project.CreateTemporaryFeature(13)
        g = tryp("volume goal IParameterGoal", lambda: vg.GetInterface("IParameterGoal"))
        tryp("SetParameter velocity 21", lambda: g.SetParameter(21))
        tryp("SetValueToCalculate max", lambda: g.SetValueToCalculate(1))
        topo = vg.GetInterface("ITopologyBasedFeature")
        body = tryp("body name", lambda: a.currentModel.GetBodies2(0, False)[0].Name)
        tryp("AddModelBody(0)", lambda: topo.AddModelBody(0, body))
        tryp("refs", lambda: call(topo, "GetReferencesNames"))
        tryp("Add volume goal", lambda: project.AddTemporaryFeature(vg))
        tryp("volume goal name", lambda: call(vg, "Name"))

        r = await a.run_flow_project()
        p("run", r.is_success, r.error, r.data)

        rh = call(project, "CreateResultHandler")
        tryp("LoadLastResults", lambda: call(rh, "LoadLastResults"))
        for pid, label in ((5, "velocity"), (0, "pressure"), (3, "temperature"), (4, "density")):
            tryp(f"MinMax4 {label}", lambda: rh.GetParameterMinMax4(pid))
            tryp(f"MinMax4 str {label}", lambda: rh.GetParameterMinMax4(str(pid)))
            tryp(f"MaxLoc4 {label}", lambda: rh.GetLocationofParameterMaximum4(pid))
            tryp(f"MinMax2 {label}", lambda: rh.GetParameterMinMax2(pid))
        for y in (0.05, 0.1, 0.15):
            ev = tryp(f"evaluator y={y}", lambda: rh.CreateParametersEvaluatorAtPoint(0.0, y, 0.0, True))
            if ev is not None:
                for pid in (5, 0, 4, 25):
                    tryp(f"  Evaluate4 {pid}", lambda: ev.Evaluate4(pid))
                    tryp(f"  Evaluate {pid}", lambda: ev.Evaluate(pid))
        ev = tryp("evaluator in the wall", lambda: rh.CreateParametersEvaluatorAtPoint(0.01, 0.1, 0.0, True))
        if ev is not None:
            tryp("  wall Evaluate4 5", lambda: ev.Evaluate4(5))
        vps = tryp("GetVisualizationParameters", lambda: call(rh, "GetVisualizationParameters"))
        if vps is not None:
            tryp("vps members", lambda: [n for n in dir(vps) if not n.startswith("_")])
    finally:
        if title and not os.environ.get("KEEP"):
            p("close", title, a._attempt(lambda: a.swApp.CloseDoc(title), default="X"))


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1]))
