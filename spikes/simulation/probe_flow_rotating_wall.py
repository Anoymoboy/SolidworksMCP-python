r"""Probe: a rotating wall (real wall with wall motion) in Flow Simulation.

    $env:PYTHONPATH = "src"
    .venv\Scripts\python.exe -u spikes\simulation\probe_flow_rotating_wall.py <folder>

A closed annulus revolved about y: a core r < 10 mm and a shell 15-18 mm
joined by 5 mm end walls; water fills 10 < r < 15 mm, 0 < y < 100 mm. A
boundary condition of type 12 (real wall) on the core's cylinder: its
parameters are listed, the angular velocity (27) set to 0.5 rad/s, and the
axis parameters looked for. Solved with internal_water.

Hand (Taylor-Couette, long cylinders): v(r) = A r + B / r with
A = -w r1^2 / (r2^2 - r1^2) = -0.4 1/s, B = w r1^2 r2^2 / (r2^2 - r1^2) =
9e-5 m^2/s: 5 mm/s at the core, 2.2 mm/s at r = 12.5 mm, 0 at the shell.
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
        assert (await a.add_centerline(0, -20, 0, 120)).is_success
        outer = [(0, -5), (18, -5), (18, 105), (0, 105)]
        hole = [(10, 0), (15, 0), (15, 100), (10, 100)]
        for loop in (outer, hole):
            for (x1, y1), (x2, y2) in zip(loop, loop[1:] + loop[:1]):
                assert (await a.add_line(x1, y1, x2, y2)).is_success
        assert (await a.exit_sketch()).is_success
        r = await a.create_revolve(RevolveParameters(angle=360))
        p("revolve", r.is_success, r.error)
        assert (await a.save_file(os.path.join(folder, "annulus.SLDPRT"))).is_success
        title = model.GetTitle()
        p("project", (await a.create_flow_project("Couette")).data)

        sess = fs.FlowSession(a)
        project = sess.project(None)
        wall = project.CreateTemporaryFeature(2)
        params = sess.parameters(wall)
        tryp("type real wall", lambda: params[41].SetLongValue(12))
        params = sess.parameters(wall)
        p("real wall types", sorted(params))
        for k in sorted(params):
            par = params[k]
            p("  ", k, sess._try(lambda: call(par, "Value")), sess._try(lambda: call(par, "LongValue")), sess._try(lambda: call(par, "BoolValue")), sess._try(lambda: par.GetStringValue()))
        if os.environ.get("AXIAL"):
            tryp("set vy", lambda: params[12].SetValue(0.005))
            tryp("vy now", lambda: call(params[12], "Value"))
        elif 27 in params:
            tryp("set w", lambda: params[27].SetValue(0.5))
            tryp("w now", lambda: call(params[27], "Value"))
        p("faces", sess.take_faces(wall, [[10, 50, 0]]))
        tryp("add wall", lambda: project.AddTemporaryFeature(wall))
        tryp("wall name", lambda: call(wall, "Name"))
        params = sess.parameters(wall)
        for k in sorted(params):
            par = params[k]
            p("  after", k, sess._try(lambda: call(par, "Value")), sess._try(lambda: call(par, "LongValue")), sess._try(lambda: call(par, "BoolValue")))
        del sess, project, wall, params

        g = await a.add_flow_goal([[15, 50, 0]], "velocity", "maximum")
        p("goal", g.is_success, g.error)
        r = await a.run_flow_project()
        p("run", r.is_success, r.error, r.data)
        f = await a.get_flow_field(
            ["velocity", "velocity_x", "velocity_z"],
            [[10.2, 50, 0], [12.5, 50, 0], [0, 50, 12.5], [14.8, 50, 0]],
        )
        p("field", f.is_success, f.error)
        for row in (f.data or {}).get("points", []):
            p("  ", row)
    finally:
        if title and not os.environ.get("KEEP"):
            p("close", title, a._attempt(lambda: a.swApp.CloseDoc(title), default="X"))


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1]))
