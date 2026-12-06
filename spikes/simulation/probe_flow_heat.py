r"""Probe: heat transfer in a Flow Simulation project (conduction, sources, temperatures).

    $env:PYTHONPATH = "src"
    .venv\Scripts\python.exe -u spikes\simulation\probe_flow_heat.py <folder>

The pipe of ``probe_flow.py`` saved into <folder>; a project with the tools,
0.01 m/s water in at 300 K (inlet parameter 10), environment pressure out.
Then through the API:

- ``FDAProject.EnableHeatTransferInSolids = True`` and the default solid
  material (``DefaultSolidMaterial`` parameter 32);
- a surface heat source (feature 3, type 42 = 0 heat generation rate,
  parameter 21 = 1 W) on the pipe's outer cylinder (r = 15 mm);
- goals: bulk-average temperature (goal 4, calculate 3) on the outlet lid,
  surface-average solid temperature on the outer face (goal 1?).

Hand: all 1 W goes into the water (outer faces are adiabatic): the bulk
temperature rises by P / (m cp) = 1 / (998 * 7.854e-7 * 4183) = 0.305 K,
to 300.305 K at the outlet.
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


def show(sess, feature, label):
    try:
        params = sess.parameters(feature)
    except AttributeError:
        params = {}
        en = call(feature, "EnumParameters")
        call(en, "Reset")
        while True:
            par = call(en, "Next")
            if par is None:
                break
            params[int(call(par, "Type"))] = par
    p(label, "types", sorted(params))
    for kind, par in sorted(params.items()):
        p("  ", kind, sess._try(lambda: call(par, "Value")), sess._try(lambda: call(par, "LongValue")), sess._try(lambda: call(par, "BoolValue")), sess._try(lambda: par.GetStringValue()))
    return params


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
        assert (await a.save_file(os.path.join(folder, "flow_heat.SLDPRT"))).is_success
        title = model.GetTitle()
        await a.create_flow_project("Heat")
        p("inlet", (await a.add_flow_boundary([[2, 0, 1]], "inlet_velocity", 0.01)).data)
        p("outlet", (await a.add_flow_boundary([[2, 200, 1]], "environment_pressure", 101325)).data)
        sess = fs.FlowSession(a)
        project = sess.project(None)
        p("features", sess.features(project))
        listed = call(project, "EnumFeatures")
        call(listed, "Reset")
        inlet = call(listed, "Next")
        params = show(sess, inlet, "inlet boundary")
        tryp("inlet T SetValue 300", lambda: params[10].SetValue(300.0))
        tryp("inlet T now", lambda: call(params[10], "Value"))
        tryp("inlet Rebuild", lambda: inlet.Rebuild(project) if hasattr(inlet, "Rebuild") else None)
        params = show(sess, inlet, "inlet re-read")

        tryp("EnableHeatTransferInSolids before", lambda: call(project, "EnableHeatTransferInSolids"))
        tryp("set conduction", lambda: setattr(project, "EnableHeatTransferInSolids", True))
        tryp("EnableHeatTransferInSolids after", lambda: call(project, "EnableHeatTransferInSolids"))
        dsm = tryp("DefaultSolidMaterial", lambda: call(project, "DefaultSolidMaterial"))
        if dsm is not None and not isinstance(dsm, str):
            dp = show(sess, dsm, "default solid")
            for path in (r"Pre-Defined\Metals\Aluminum", r"Pre-Defined\Alloys\Steel Stainless 321", r"Pre-Defined\Nonsense\X"):
                tryp(f"SetStringValue {path}", lambda: dp[32].SetStringValue(path))
                tryp("  now", lambda: dp[32].GetStringValue())
            tryp("final aluminium", lambda: dp[32].SetStringValue(r"Pre-Defined\Metals\Aluminum"))
            tryp("  now", lambda: dp[32].GetStringValue())

        src = project.CreateTemporaryFeature(3)
        sp = show(sess, src, "surface source")
        if 42 in sp:
            tryp("type heat rate", lambda: sp[42].SetLongValue(0))
        sp = show(sess, src, "surface source after type")
        if 21 in sp:
            tryp("power 1 W", lambda: sp[21].SetValue(1.0))
        p("source faces", sess.take_faces(src, [[15, 100, 0]]))
        tryp("add source", lambda: project.AddTemporaryFeature(src))
        tryp("source name", lambda: call(src, "Name"))

        g = await a.add_flow_goal([[2, 200, 1]], "temperature", "bulk_average")
        p("goal T out", g.is_success, g.error, g.data)
        g = await a.add_flow_goal([[2, 0, 1]], "temperature", "bulk_average")
        p("goal T in", g.is_success, g.error, g.data)
        sess = fs.FlowSession(a)
        project = sess.project(None)
        sg = project.CreateTemporaryFeature(12)
        gi = sg.GetInterface("IParameterGoal")
        tryp("solid T goal SetParameter 1", lambda: gi.SetParameter(1))
        tryp("solid T goal SetValueToCalculate 1", lambda: gi.SetValueToCalculate(1))
        p("solid goal faces", sess.take_faces(sg, [[15, 100, 0]]))
        tryp("add solid goal", lambda: project.AddTemporaryFeature(sg))
        tryp("solid goal name", lambda: call(sg, "Name"))
        g = await a.add_flow_goal([[2, 200, 1]], "mass_flow")
        p("goal m out", g.is_success, g.error, g.data)

        r = await a.run_flow_project()
        p("run", r.is_success, r.error)
        for row in (r.data or {}).get("goals", []):
            p("  ", row)
        f = await a.get_flow_field(["temperature"], [[0, 100, 0], [10, 100, 0], [12, 100, 0]])
        p("field", f.is_success, f.error, f.data)
    finally:
        if title and not os.environ.get("KEEP"):
            p("close", title, a._attempt(lambda: a.swApp.CloseDoc(title), default="X"))


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1]))
