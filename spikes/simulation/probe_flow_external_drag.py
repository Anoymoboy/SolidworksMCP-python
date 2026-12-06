r"""Probe: external flow past a sphere, drag from a force goal (Flow Simulation).

    $env:PYTHONPATH = "src"
    .venv\Scripts\python.exe -u spikes\simulation\probe_flow_external_drag.py <folder> [velocity]

A 20 mm sphere (revolved half circle about y), saved into <folder>, with a
project from the ``external_air`` template (made in the wizard: external,
air). The free stream is set through the global initial conditions
(parameters 9 pressure, 10 temperature, 11-13 velocity x/y/z); an X-force
goal (``nikGoalParameter_XForceGoal`` 10) on the sphere's faces.

Hand (Re = V D / nu, nu = 1.516e-5 m^2/s, rho = 1.204 kg/m^3): Schiller-
Naumann Cd = 24 / Re (1 + 0.15 Re^0.687); at V = 0.075 m/s, Re = 99,
Cd = 1.09, drag = Cd rho V^2 / 2 pi D^2 / 4 = 1.16e-6 N.
"""

# ruff: noqa: B023 - each lambda runs at once

from __future__ import annotations

import asyncio
import glob
import math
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


async def main(folder, velocity):
    os.makedirs(folder, exist_ok=True)
    a = PyWin32Adapter({})
    await a.connect()
    title = None
    try:
        assert (await a.create_part(template=template())).is_success
        model = _sw_type_info.flagged(a.currentModel, "IModelDoc2")
        flag(a, model, "GetTitle")
        assert (await a.create_sketch("Front")).is_success
        assert (await a.add_centerline(0, -15, 0, 15)).is_success
        r = await a.add_arc_3_point([0, -10], [0, 10], [10, 0])
        p("arc", r.is_success, r.error)
        assert (await a.add_line(0, 10, 0, -10)).is_success
        assert (await a.exit_sketch()).is_success
        r = await a.create_revolve(RevolveParameters(angle=360))
        p("revolve", r.is_success, r.error)
        assert (await a.save_file(os.path.join(folder, "sphere.SLDPRT"))).is_success
        title = model.GetTitle()
        made = await a.create_flow_project("Drag", "external_air")
        p("project", made.is_success, made.error, made.data)

        sess = fs.FlowSession(a)
        project = sess.project(None)
        gic = call(project, "GlobalInitialConditions")
        gp = sess.parameters(gic)
        en = None
        p("gic types", sorted(gp))
        for k in sorted(gp):
            p("  ", k, sess._try(lambda: call(gp[k], "Value")))
        level = int(os.environ.get("MESH_LEVEL", "0"))
        if level:
            gms = call(project, "GlobalMeshSettings")
            mp = sess.parameters(gms)
            p("mesh types", sorted(mp))
            for k in sorted(mp):
                p("  mesh", k, sess._try(lambda: call(mp[k], "Value")), sess._try(lambda: call(mp[k], "LongValue")), sess._try(lambda: call(mp[k], "BoolValue")))
            if 7 in mp:
                tryp("SetLongValue level", lambda: mp[7].SetLongValue(level))
                tryp("SetValue level", lambda: mp[7].SetValue(float(level)))
                tryp("level now", lambda: (call(mp[7], "LongValue")))
        tryp("set vx", lambda: gp[11].SetValue(velocity))
        tryp("vx now", lambda: call(gp[11], "Value"))

        feat = project.CreateTemporaryFeature(12)
        g = feat.GetInterface("IParameterGoal")
        tryp("SetParameter X force", lambda: g.SetParameter(10))
        tryp("SetValueToCalculate (none)", lambda: g.SetValueToCalculate(2))
        p("faces", sess.take_faces(feat, [[10, 0, 0]]))
        tryp("add goal", lambda: project.AddTemporaryFeature(feat))
        tryp("goal name", lambda: call(feat, "Name"))
        feat = project.CreateTemporaryFeature(12)
        g = feat.GetInterface("IParameterGoal")
        tryp("SetParameter Y force", lambda: g.SetParameter(11))
        p("faces", sess.take_faces(feat, [[10, 0, 0]]))
        tryp("add goal", lambda: project.AddTemporaryFeature(feat))
        del sess, project, gic, gp, en, feat, g

        # run_flow_project requires a pressure opening: call the solve directly here
        sess = fs.FlowSession(a)
        project = sess.project(None)
        doc = sess.doc()
        call(doc, "Save")
        doc.Rebuild(True, True, False, True, False)
        tryp("Solve2", lambda: project.Solve2(True, True, True, False))
        p("goals", sess.goals(project))
        nu, rho, d = 1.516e-5, 1.204, 0.02
        re = velocity * d / nu
        cd = 24 / re * (1 + 0.15 * re**0.687)
        p("hand Re", round(re, 1), "Cd", round(cd, 3), "drag N", cd * rho * velocity**2 / 2 * math.pi * d**2 / 4)
    finally:
        if title and not os.environ.get("KEEP"):
            p("close", title, a._attempt(lambda: a.swApp.CloseDoc(title), default="X"))


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1], float(sys.argv[2]) if len(sys.argv) > 2 else 0.075))
