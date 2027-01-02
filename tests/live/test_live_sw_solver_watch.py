"""A COM call that SolidWorks lost is cancelled, on real SolidWorks.

Now and then ``STAR.exe`` stops for good in the middle of a solve and
``RunAnalysis`` never returns (COM pitfall #144). That cannot be brought about
at will. Ending the stuck solver and solving again is tested with simulated
processes only (``tests/solidworks_mcp/adapters/solidworks/test_solver_watch.py``):
a test that suspends a real solver could hit another client's, or leave one
suspended.

Here a message box holds a real call open and a pretend solver counts as stuck.
The box stays open after the call is cancelled and its text cannot be read from
outside, so **a person has to press OK**. The test sends nothing to any window
or process and runs only with ``SW_TEST_MANUAL=1``.

Run with::

    $env:SW_TEST_MANUAL = "1"
    powershell -ExecutionPolicy Bypass -File tests\\scripts\\live_demo.ps1 `
        -Test tests/live/test_live_sw_solver_watch.py::test_a_call_that_does_not_come_back_is_cancelled

Collected only with ``SOLIDWORKS_MCP_RUN_REAL_INTEGRATION=1`` on Windows (see
``tests/live/conftest.py``).
"""

from __future__ import annotations

import os
import time

import pytest

from solidworks_mcp.adapters.solidworks import solver_watch
from solidworks_mcp.adapters.solidworks.dialog_watch import solidworks_dialogs
from tests.live.evidence import evidence


@pytest.mark.skipif(
    os.getenv("SW_TEST_MANUAL") != "1", reason="a person has to close the dialog"
)
@pytest.mark.asyncio
async def test_a_call_that_does_not_come_back_is_cancelled(scratch, monkeypatch):
    """A message box holds a real call open, as when SOLIDWORKS lost a solve."""
    import pythoncom

    from solidworks_mcp.adapters.sw_type_info import flagged

    monkeypatch.setattr(solver_watch, "RETURN_SECONDS", 1.0)
    monkeypatch.setenv("SOLIDWORKS_MCP_SOLVER_STALL_SECONDS", "2")
    owner = scratch.adapter._session_owner()
    before = {box.hwnd for box in solidworks_dialogs(pid=owner.pid)}
    app = flagged(scratch.adapter.swApp, "ISldWorks")
    text = "Cancel test: wait 20 seconds, then press OK."
    errors: list[int] = []
    # A pretend stuck solver in the first round, none in the second.
    solvers = [{1: solver_watch.Usage(0.0, 0, 0, created=1, owned=True)}, {}]

    def call() -> str:
        if errors:
            return "answered"
        try:
            return app.SendMsgToUser2(text, 2, 2)
        except pythoncom.com_error as exc:
            errors.append(exc.hresult & 0xFFFFFFFF)
            raise

    def watch(seconds: float) -> solver_watch.SolverWatch:
        # The first look, before the call, finds no solver.
        looks, seen = iter([{}]), solvers.pop(0)
        return solver_watch.SolverWatch(
            seconds,
            reader=lambda: next(looks, seen),
            ender=lambda _pid, _created: None,
        )

    started = time.monotonic()
    try:
        outcome = solver_watch.run_watched(call, watch=watch)
        waited = time.monotonic() - started
    finally:
        # Only looks: a box left open makes the meshing of a later test hang.
        give_up = time.monotonic() + 120
        while {box.hwnd for box in solidworks_dialogs(pid=owner.pid)} - before:
            assert time.monotonic() < give_up, "a message box is still open"
            time.sleep(1)
    assert errors, "the box was closed before the call was cancelled"
    evidence("cancelled call", {"seconds": round(waited, 1), "error": hex(errors[0])})

    assert outcome == ("answered", True)
    assert errors == [0x80010002]
    assert 2 < waited < 15
    assert str(app.RevisionNumber())
