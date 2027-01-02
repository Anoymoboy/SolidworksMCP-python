"""The solver watch ends a stuck STAR.exe and leaves a working one alone."""

from __future__ import annotations

import sys
import threading
from types import SimpleNamespace
from typing import Any

import pytest

from solidworks_mcp.adapters.solidworks import solver_watch
from solidworks_mcp.adapters.solidworks.session_owner import Process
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

_SW = Process(1, 50)


def _idle(created: int = 100, owned: bool = True) -> Usage:
    """A solver that has done nothing yet, by default this call's."""
    return Usage(0.0, 0, 0, created, owned)


class _Clock:
    def __init__(self) -> None:
        self.now = 100.0

    def __call__(self) -> float:
        return self.now


def _watch(
    solvers: dict[int, Usage], ended: list[int], clock: _Clock, before: Any = None
) -> SolverWatch:
    """A watch over ``solvers``, checked by hand instead of from its thread.

    ``before`` holds the solvers (id: start time) from before the call.
    """
    watch = SolverWatch(
        60.0,
        reader=lambda: solvers,
        ender=lambda pid, _created: ended.append(pid),
        clock=clock,
    )
    watch._before = before or {}
    return watch


def _stall(watch: SolverWatch, clock: _Clock) -> None:
    """Two looks with more than the stall time between them."""
    watch.check()
    clock.now += 61
    watch.check()


def test_a_solver_that_does_nothing_is_ended_once() -> None:
    clock, ended = _Clock(), []
    solvers = {7: Usage(19.0, 40_000_000, 90_000, 100, True)}
    watch = _watch(solvers, ended, clock)

    watch.check()
    clock.now += 59
    solvers[7] = Usage(20.8, 40_000_500, 90_100, 100, True)  # 3 % of a processor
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
    solvers = {7: _idle()}
    watch = _watch(solvers, ended, clock)

    for _ in range(20):
        watch.check()
        clock.now += 30
        used = (a + b for a, b in zip(solvers[7][:3], step[:3], strict=True))
        solvers[7] = Usage(*used, 100, True)

    assert ended == [] and watch.stopped == []


@pytest.mark.parametrize(
    ("before", "now"),
    [(100, 100), (0, 100), (100, 0)],
    ids=["same", "unreadable then", "unreadable now"],
)
def test_a_solver_from_before_the_call_is_not_touched(before: int, now: int) -> None:
    clock, ended = _Clock(), []
    watch = _watch({7: _idle(now)}, ended, clock, before={7: before})

    _stall(watch, clock)

    assert ended == []


def test_an_old_id_with_a_new_start_time_is_a_new_solver() -> None:
    clock, ended = _Clock(), []
    watch = _watch({7: _idle(200)}, ended, clock, before={7: 100})

    _stall(watch, clock)

    assert ended == [7]


@pytest.mark.parametrize(
    "solvers",
    [
        {7: _idle(owned=False)},
        {7: _idle(created=0)},
        {7: _idle(), 8: _idle()},
    ],
    ids=["another SOLIDWORKS started it", "unreadable", "two at once"],
)
def test_a_solver_that_may_not_be_ours_is_left_to_run(
    solvers: dict[int, Usage],
) -> None:
    clock, ended = _Clock(), []
    watch = _watch(solvers, ended, clock)

    _stall(watch, clock)
    solvers.pop(8, None)  # of two, nothing tells later which one is left
    _stall(watch, clock)

    assert ended == [] and watch.stopped == []
    assert 7 in watch._left


def test_the_solver_of_another_client_does_not_shield_ours() -> None:
    """Claude and Codex each solve in a SOLIDWORKS of their own; ours is stuck."""
    clock, ended = _Clock(), []
    watch = _watch({7: _idle(owned=False), 8: _idle()}, ended, clock)

    _stall(watch, clock)

    assert ended == [8]


def test_nothing_is_ended_when_the_first_look_failed() -> None:
    """Every running solver looked new then, also another client's."""
    clock, ended, looks = _Clock(), [], iter([None])

    def reader() -> dict[int, Usage]:
        if next(looks, 1) is None:
            raise OSError("no process list")
        return {7: _idle()}

    watch = SolverWatch(
        60.0, reader=reader, ender=lambda *who: ended.append(who), clock=clock
    )
    watch._run = lambda: None  # type: ignore[method-assign]
    with watch:
        _stall(watch, clock)

    assert ended == []


def test_nothing_is_ended_once_the_call_returned() -> None:
    clock, ended, cancelled = _Clock(), [], []
    watch = _watch({7: _idle()}, ended, clock)
    watch._canceller = cancelled.append
    watch.check()
    watch.__exit__()
    clock.now += 61
    watch.check()
    watch.stopped = [7]
    watch.check()

    assert ended == [] and cancelled == []


def test_the_watch_reads_the_solvers_of_its_owner(monkeypatch) -> None:
    asked: list[Process | None] = []
    monkeypatch.setattr(
        solver_watch, "solver_usage", lambda owner: asked.append(owner) or {}
    )
    SolverWatch(60.0, owner=_SW).check()
    SolverWatch(60.0).check()
    assert asked == [_SW, None]


def test_a_solver_that_cannot_be_ended_is_tried_again() -> None:
    clock, tries = _Clock(), []

    def refuse(pid: int, _created: int) -> None:
        tries.append(pid)
        raise OSError("access denied")

    watch = SolverWatch(60.0, reader=lambda: {7: _idle()}, ender=refuse, clock=clock)
    watch._before = {}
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
        reader=lambda: {7: _idle()},
        ender=lambda _pid, _created: None,
        canceller=cancel,
        clock=clock,
    )
    watch._before = {}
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
    solvers = {1: _idle()}
    ended: list[int] = []

    with SolverWatch(
        0.04,
        reader=lambda: dict(solvers),
        ender=lambda pid, _created: ended.append(pid),
    ) as watch:
        solvers[2] = _idle()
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


_TREE = {1: (0, "SLDWORKS.exe"), 2: (1, "STAR.exe"), 3: (4, "star.exe")}


def _times(_handle: Any) -> tuple[int, float]:
    return 100, 2.5


class _Process:
    def GetProcessIoCounters(self, _handle: int) -> dict[str, int]:
        return {"ReadTransferCount": 30, "WriteTransferCount": 12}

    def GetProcessMemoryInfo(self, _handle: int) -> dict[str, int]:
        return {"PageFaultCount": 9}


class _Api:
    def __init__(self) -> None:
        self.ended: list[tuple[int, int]] = []
        self.access: list[int] = []

    def OpenProcess(self, access: int, _inherit: bool, pid: int) -> int:
        self.access.append(access)
        if pid == 3:
            raise OSError("access denied")
        return pid

    def TerminateProcess(self, handle: int, code: int) -> None:
        self.ended.append((handle, code))


def test_only_the_solver_program_is_read() -> None:
    """One that may not be opened is listed, so that it never looks new."""
    found = solver_usage(
        _SW,
        (_Process(), _Api()),
        _times,
        lambda: _TREE,
        lambda pid, owner, tree: (pid, owner, tree) == (2, _SW, _TREE),
    )

    assert found == {2: Usage(2.5, 42, 9, 100, True), 3: Usage(0.0, 0, 0)}


def test_without_an_owner_no_solver_is_ours() -> None:
    found = solver_usage(None, (_Process(), _Api()), _times, lambda: _TREE)

    assert found[2] == Usage(2.5, 42, 9, 100, False)


def test_a_process_list_that_fails_is_not_an_empty_one() -> None:
    def broken() -> dict[int, tuple[int, str]]:
        raise OSError("no process list")

    with pytest.raises(OSError, match="no process list"):
        solver_usage(_SW, (_Process(), _Api()), tree=broken)


def test_only_the_very_process_is_ended() -> None:
    """The id can belong to another program by then."""
    api = _Api()

    with pytest.raises(OSError, match="another one now"):
        end_process(2, 99, api, _times)
    assert api.ended == []

    end_process(2, 100, api, _times)
    assert api.ended == [(2, 1)]
    assert api.access[-1] == 0x1001  # the same handle reads the time and ends it


def test_pywin32_is_imported_when_needed_and_may_be_missing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    api = _Api()
    monkeypatch.setitem(sys.modules, "win32process", _Process())
    monkeypatch.setitem(sys.modules, "win32api", api)
    assert list(solver_usage(times=_times, tree=lambda: _TREE)) == [2, 3]
    end_process(2, 100, times=_times)
    assert api.ended == [(2, 1)]

    monkeypatch.setitem(sys.modules, "win32process", None)
    assert solver_usage() == {}
