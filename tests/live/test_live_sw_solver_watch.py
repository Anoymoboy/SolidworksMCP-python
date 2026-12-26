"""A Simulation solver that stops working is ended and the study run again.

Now and then ``STAR.exe`` stops for good in the middle of a solve and
``RunAnalysis`` never returns (COM pitfall #144). That cannot be brought about
at will, so this test suspends the solver process of a real solve instead: to
the watch it looks the same (no processor time, no data moved). The server has
to end it after ``SOLIDWORKS_MCP_SOLVER_STALL_SECONDS``, start the study once
more and return the right answer, with SOLIDWORKS and the part still there.

Run with::

    powershell -ExecutionPolicy Bypass -File tests\\scripts\\live_demo.ps1 `
        -Test tests/live/test_live_sw_solver_watch.py::test_a_stuck_solver_is_ended_and_the_study_solved

Collected only with ``SOLIDWORKS_MCP_RUN_REAL_INTEGRATION=1`` on Windows (see
``tests/live/conftest.py``); needs a licence that includes Simulation.
"""

from __future__ import annotations

import ctypes
import threading
import time

import pytest

from solidworks_mcp.adapters.solidworks.solver_watch import solver_usage
from tests.live.evidence import evidence
from tests.live.test_live_sw_static_simulation import _AXIAL_MM, _bar, _ok, _tools

_PROCESS_SUSPEND_RESUME = 0x0800


def _suspend_the_first_solver(before: set[int], suspended: list[int]) -> None:
    """Suspend the first ``STAR.exe`` that appears (gives up after a minute)."""
    import win32api

    give_up = time.monotonic() + 60
    while time.monotonic() < give_up:
        for pid in set(solver_usage()) - before:
            handle = win32api.OpenProcess(_PROCESS_SUSPEND_RESUME, False, pid)
            ctypes.windll.ntdll.NtSuspendProcess(int(handle))
            suspended.append(pid)
            return
        time.sleep(0.02)


@pytest.mark.asyncio
async def test_a_stuck_solver_is_ended_and_the_study_solved(
    scratch, tmp_path, monkeypatch
):
    monkeypatch.setenv("SOLIDWORKS_MCP_SOLVER_STALL_SECONDS", "6")
    adapter = scratch.adapter
    tools = await _tools(adapter)
    fixed_end, free_end = await _bar(adapter, tools)
    path = str(tmp_path / "stuck_bar.sldprt")
    scratch.written_files.append(path)
    assert (await adapter.save_file(path)).is_success
    await _ok(tools["create_study"], {"name": "Stuck"})
    await _ok(tools["set_study_material"], {"material_name": "Plain Carbon Steel"})
    await _ok(tools["add_fixture"], {"faces": [fixed_end]})
    await _ok(
        tools["add_load"], {"faces": [free_end], "load_type": "force", "value": 1000}
    )
    await _ok(tools["mesh_study"], {"element_size_mm": 2.0})

    suspended: list[int] = []
    helper = threading.Thread(
        target=_suspend_the_first_solver,
        args=(set(solver_usage()), suspended),
        daemon=True,
    )
    helper.start()
    started = time.monotonic()
    run = await tools["run_study"]()
    waited = time.monotonic() - started
    helper.join(timeout=5)
    evidence("run_study with a stuck solver", {"seconds": round(waited, 1), **run})

    assert suspended, "no solver was seen, so nothing was tested"
    assert run["status"] == "success", run
    assert run["data"]["solver_restarted"] is True
    assert "started again" in run["message"]
    assert waited < 60
    assert not set(suspended) & set(solver_usage())

    results = await _ok(tools["get_study_results"])
    stretch = results["displacement_mm"]["max_resultant"]["value"]
    assert stretch == pytest.approx(_AXIAL_MM, rel=0.02)
