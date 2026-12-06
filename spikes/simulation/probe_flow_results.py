r"""Probe: results anywhere in a solved flow project (the open part).

    $env:PYTHONPATH = "src"
    .venv\Scripts\python.exe -u spikes\simulation\probe_flow_results.py

Runs on the part ``probe_flow_fluids.py`` leaves open (air project set up),
solves it, then tries ``FDAResultHandler.GetParameterMinMax4`` /
``GetLocationofParameterMaximum4`` / ``...Minimum4`` and
``CreateParametersEvaluatorAtPoint`` + ``Evaluate4`` on the pipe's axis
(developed laminar flow: twice the mean velocity).
"""

# ruff: noqa: B023 - each lambda runs at once

from __future__ import annotations

import asyncio

from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter
from solidworks_mcp.adapters.solidworks import flow_simulation as fs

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


async def main():
    a = PyWin32Adapter({})
    await a.connect()
    a.currentModel = a.swApp.ActiveDoc
    r = await a.run_flow_project()
    p("run", r.is_success, r.error, r.data)
    sess = fs.FlowSession(a)
    project = sess.project(None)
    rh = call(project, "CreateResultHandler")
    tryp("LoadLastResults", lambda: call(rh, "LoadLastResults"))
    for pid, label in ((5, "velocity"), (0, "pressure"), (3, "temperature"), (4, "density")):
        tryp(f"MinMax4 {label}", lambda: rh.GetParameterMinMax4(pid))
        tryp(f"MinMax4 str {label}", lambda: rh.GetParameterMinMax4(str(pid)))
        tryp(f"MaxLoc4 {label}", lambda: rh.GetLocationofParameterMaximum4(pid))
        tryp(f"MinLoc4 {label}", lambda: rh.GetLocationofParameterMinimum4(pid))
    for y in (0.05, 0.1, 0.15):
        ev = tryp(f"evaluator y={y}", lambda: rh.CreateParametersEvaluatorAtPoint(0.0, y, 0.0, True))
        if ev is not None:
            for pid in (5, 0, 4, 25):
                tryp(f"  Evaluate4 {pid}", lambda: ev.Evaluate4(pid))
    ev = tryp("evaluator in the wall", lambda: rh.CreateParametersEvaluatorAtPoint(0.01, 0.1, 0.0, True))
    if ev is not None:
        tryp("  wall Evaluate4 5", lambda: ev.Evaluate4(5))
    ev = tryp("evaluator outside", lambda: rh.CreateParametersEvaluatorAtPoint(1.0, 1.0, 1.0, True))
    if ev is not None:
        tryp("  outside Evaluate4 5", lambda: ev.Evaluate4(5))


if __name__ == "__main__":
    asyncio.run(main())
