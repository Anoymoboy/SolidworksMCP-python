"""The solver watch ends a stuck STAR.exe and leaves a working one alone."""

from __future__ import annotations

import sys
import threading
from types import SimpleNamespace
from typing import Any

import pytest

from solidworks_mcp.adapters.solidworks import solver_watch
from solidworks_mcp.adapters.solidworks.solver_watch import (
    SolverWatch,
    Usage,
    allow_cancel,
    cancel_call,
    end_process,
    run_watched,
    solver_usage,
    stall_seconds,
)


class _Clock:
    def __init__(self) -> None:
        self.now = 100.0

    def __call__(self) -> float:
        return self.now


def _watch(
    solvers: dict[int, Usage], ended: list[int], clock: _Clock, before: Any = ()
) -> SolverWatch:
    """A watch over ``solvers``, checked by hand instead of from its thread."""
    watch = SolverWatch(60.0, reader=lambda: solvers, ender=ended.append, clock=clock)
    watch._before = set(before)
    return watch


def test_a_solver_that_does_nothing_is_ended_once() -> None:
    clock, ended = _Clock(), []
    solvers = {7: Usage(19.0, 40_000_000, 90_000)}
    watch = _watch(solvers, ended, clock)

    watch.check()
    clock.now += 59
    solvers[7] = Usage(20.8, 40_000_500, 90_100)  # 3 % of a processor
    watch.check()
    assert ended == []

    clock.now += 1
    watch.check()
    clock.now += 100
    watch.check()

    assert ended == [7] and watch.stopped == [7]


@pytest.mark.parametrize(
    "step",
    [Usage(3.1, 0, 0), Usage(0.0, 600_000, 0), Usage(0.0, 0, 3_000)],
    ids=["computing", "reading or writing", "paging"],
)
def test_a_solver_that_makes_progress_is_left_alone(step: Usage) -> None:
    clock, ended = _Clock(), []
    solvers = {7: Usage(0.0, 0, 0)}
    watch = _watch(solvers, ended, clock)

    for _ in range(20):
        watch.check()
        clock.now += 30
        solvers[7] = Usage(*(a + b for a, b in zip(solvers[7], step, strict=True)))

    assert ended == [] and watch.stopped == []


def test_a_solver_from_before_the_call_is_not_touched() -> None:
    clock, ended = _Clock(), []
    watch = _watch({7: Usage(0.0, 0, 0)}, ended, clock, before=[7])

    watch.check()
    clock.now += 500
    watch.check()

    assert ended == []


def test_a_solver_that_cannot_be_ended_is_tried_again() -> None:
    clock, tries = _Clock(), []

    def refuse(pid: int) -> None:
        tries.append(pid)
        raise OSError("access denied")

    watch = SolverWatch(
        60.0, reader=lambda: {7: Usage(0.0, 0, 0)}, ender=refuse, clock=clock
    )
    watch.check()
    for _ in range(2):
        clock.now += 60
        watch.check()

    assert tries == [7, 7] and watch.stopped == []


@pytest.mark.parametrize("refusals", [0, 2])
def test_a_call_that_does_not_return_after_that_is_cancelled(refusals: int) -> None:
    """Live: the solver was ended, but SOLIDWORKS never answered the call."""
    clock, cancelled, tries = _Clock(), [], []

    def cancel(thread_id: int) -> None:
        tries.append(thread_id)
        if len(tries) <= refusals:
            raise OSError("not now")
        cancelled.append(thread_id)

    watch = SolverWatch(
        60.0,
        reader=lambda: {7: Usage(0.0, 0, 0)},
        ender=lambda _pid: None,
        canceller=cancel,
        clock=clock,
    )
    watch.check()
    clock.now += 60
    watch.check()
    assert watch.stopped == [7]
    clock.now += solver_watch.RETURN_SECONDS - 1
    watch.check()
    assert tries == [] and not watch.cancelled

    clock.now += 1
    for _ in range(5):
        watch.check()

    assert cancelled == [threading.get_native_id()] and watch.cancelled
    assert len(tries) == refusals + 1


def test_a_call_is_only_cancelled_after_its_solver_was_ended() -> None:
    clock, tries = _Clock(), []
    watch = SolverWatch(60.0, reader=dict, canceller=tries.append, clock=clock)

    watch.check()
    clock.now += 10_000
    watch.check()

    assert tries == [] and not watch.cancelled


def test_the_helper_thread_watches_during_the_call() -> None:
    """Entered with one solver running; the call's own appears afterwards."""
    solvers = {1: Usage(0.0, 0, 0)}
    ended: list[int] = []

    with SolverWatch(0.04, reader=lambda: dict(solvers), ender=ended.append) as watch:
        solvers[2] = Usage(0.0, 0, 0)
        for _ in range(200):
            if ended:
                break
            watch._stop.wait(0.01)

    assert ended == [2] and watch.stopped == [2]
    assert watch._thread is not None and not watch._thread.is_alive()


def test_a_failed_read_is_not_fatal() -> None:
    def broken() -> dict[int, Usage]:
        raise OSError("no")

    watch = SolverWatch(60.0, reader=broken)
    watch.check()

    assert watch.stopped == []


# --- running the study ------------------------------------------------------


class _Guard:
    """Stands in for the watch: says per start whether the solver was ended."""

    def __init__(self, stops: list[bool]) -> None:
        self._stops = stops
        self.stopped: list[int] = []

    def __call__(self, seconds: float) -> _Guard:
        assert seconds == 60.0
        return self

    def __enter__(self) -> _Guard:
        self.stopped = [7] if self._stops.pop(0) else []
        return self

    def __exit__(self, *_: Any) -> None:
        return None


@pytest.fixture
def _stall_time(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SOLIDWORKS_MCP_SOLVER_STALL_SECONDS", "60")


@pytest.mark.usefixtures("_stall_time")
def test_a_normal_solve_runs_once() -> None:
    calls: list[int] = []

    assert run_watched(lambda: calls.append(1) or 0, _Guard([False])) == (0, False)
    assert calls == [1]


@pytest.mark.usefixtures("_stall_time")
def test_a_stuck_solve_is_started_once_more() -> None:
    codes = [99, 0]

    assert run_watched(lambda: codes.pop(0), _Guard([True, False])) == (0, True)


@pytest.mark.usefixtures("_stall_time")
def test_an_error_from_the_ended_solve_is_not_the_answer() -> None:
    calls: list[int] = []

    def run() -> int:
        calls.append(1)
        if len(calls) == 1:
            raise RuntimeError("the solver ended")
        return 0

    assert run_watched(run, _Guard([True, False])) == (0, True)


@pytest.mark.usefixtures("_stall_time")
def test_an_ordinary_error_goes_through() -> None:
    def run() -> int:
        raise ValueError("no mesh")

    with pytest.raises(ValueError, match="no mesh"):
        run_watched(run, _Guard([False]))


@pytest.mark.usefixtures("_stall_time")
def test_stuck_twice_is_an_error_that_says_what_to_do() -> None:
    with pytest.raises(RuntimeError, match=r"twice .*Save the model.*restart"):
        run_watched(lambda: 0, _Guard([True, True]))


def test_zero_turns_the_watch_off(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SOLIDWORKS_MCP_SOLVER_STALL_SECONDS", "0")

    def no_watch(_seconds: float) -> SolverWatch:
        raise AssertionError("no watch when turned off")

    assert run_watched(lambda: 5, no_watch) == (5, False)


def test_the_stall_time_comes_from_the_environment(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("SOLIDWORKS_MCP_SOLVER_STALL_SECONDS", raising=False)
    assert stall_seconds() == 60.0
    for text, seconds in (("90", 90.0), ("-3", 0.0), ("soon", 60.0)):
        monkeypatch.setenv("SOLIDWORKS_MCP_SOLVER_STALL_SECONDS", text)
        assert stall_seconds() == seconds


# --- cancelling a COM call --------------------------------------------------


class _Ole32:
    def __init__(self, answer: int = 0) -> None:
        self.calls: list[tuple[Any, ...]] = []
        self.answer = answer

    def CoEnableCallCancellation(self, _reserved: None) -> None:
        self.calls.append(("enable",))

    def CoDisableCallCancellation(self, _reserved: None) -> None:
        self.calls.append(("disable",))

    def CoCancelCall(self, thread_id: int, timeout: int) -> int:
        self.calls.append(("cancel", thread_id, timeout))
        return self.answer


def test_calls_can_be_cancelled_only_while_the_watch_runs(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ole32 = _Ole32()
    monkeypatch.setattr(
        solver_watch.ctypes, "windll", SimpleNamespace(ole32=ole32), raising=False
    )

    with SolverWatch(60.0, reader=dict):
        assert ole32.calls == [("enable",)]
        cancel_call(5)

    assert ole32.calls == [("enable",), ("cancel", 5, 0), ("disable",)]


def test_a_refused_cancel_is_an_error(monkeypatch: pytest.MonkeyPatch) -> None:
    windll = SimpleNamespace(ole32=_Ole32(answer=-2147417851))
    monkeypatch.setattr(solver_watch.ctypes, "windll", windll, raising=False)

    with pytest.raises(OSError, match="0x80010105"):
        cancel_call(5)


def test_off_windows_there_is_nothing_to_enable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delattr(solver_watch.ctypes, "windll", raising=False)

    allow_cancel(True)


# --- reading and ending processes -------------------------------------------


class _Process:
    paths = {
        1: "C:\\Program Files\\SOLIDWORKS\\SLDWORKS.exe",
        2: "C:\\Program Files\\SOLIDWORKS\\Simulation\\STAR.exe",
    }

    def EnumProcesses(self) -> list[int]:
        return [1, 2, 3]

    def GetModuleFileNameEx(self, handle: int, _module: int) -> str:
        return self.paths[handle]

    def GetProcessIoCounters(self, _handle: int) -> dict[str, int]:
        return {"ReadTransferCount": 30, "WriteTransferCount": 12}

    def GetProcessMemoryInfo(self, _handle: int) -> dict[str, int]:
        return {"PageFaultCount": 9}


class _Api:
    def __init__(self) -> None:
        self.ended: list[tuple[int, int]] = []

    def OpenProcess(self, _access: int, _inherit: bool, pid: int) -> int:
        if pid == 3:
            raise OSError("access denied")
        return pid

    def TerminateProcess(self, handle: int, code: int) -> None:
        self.ended.append((handle, code))


def test_only_the_solver_program_is_read() -> None:
    found = solver_usage((_Process(), _Api()), cpu_seconds=lambda _handle: 2.5)

    assert found == {2: Usage(2.5, 42, 9)}


class _Kernel32:
    """``GetProcessTimes`` for a process with 0.5 s kernel and 2 s user time."""

    def __init__(self, works: bool) -> None:
        self.works = works

    def GetProcessTimes(self, _handle: Any, *times: Any) -> bool:
        for slot, value in zip(times, (1, 0, 5_000_000, 20_000_000), strict=True):
            slot._obj.value = value
        return self.works


def test_the_processor_time_comes_from_windows(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Not from pywin32, whose version fails without ``win32timezone``."""
    windll = SimpleNamespace(kernel32=_Kernel32(works=True))
    monkeypatch.setattr(solver_watch.ctypes, "windll", windll, raising=False)
    assert solver_usage((_Process(), _Api())) == {2: Usage(2.5, 42, 9)}

    windll.kernel32.works = False
    with pytest.raises(OSError, match="GetProcessTimes"):
        solver_usage((_Process(), _Api()))


def test_pywin32_is_imported_when_needed_and_may_be_missing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    api = _Api()
    monkeypatch.setitem(sys.modules, "win32process", _Process())
    monkeypatch.setitem(sys.modules, "win32api", api)
    assert list(solver_usage(cpu_seconds=lambda _handle: 0.0)) == [2]
    end_process(2)
    assert api.ended == [(2, 1)]

    monkeypatch.setitem(sys.modules, "win32process", None)
    assert solver_usage() == {}
