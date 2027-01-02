"""Stop a SOLIDWORKS Simulation solver that has stopped working on a study.

``ICWStudy.RunAnalysis`` starts the solver program (``STAR.exe``) and waits for
it. Now and then the solver stops for good in the middle of a solve: it goes on
trying to open one file and does nothing else (COM pitfall #144). The call then
never returns, the server waits with it, and SOLIDWORKS can crash when the
client gives up. Ending only the solver program leaves SOLIDWORKS and the open
documents as they were, and ``RunAnalysis`` mostly returns then. When it does
not, SOLIDWORKS has lost the call, though it answers every other one: the watch
then cancels the call (``CoCancelCall``), and the study can be run again.

:class:`SolverWatch` runs beside the call. A helper thread reads what each
solver started during the call has used (processor time, bytes read and written,
page faults) and ends one that did next to nothing for ``timeout`` seconds. A
long solve keeps at least one of the three busy, so it is left alone. The
thread touches only process handles and that cancel request, never a SOLIDWORKS
object (the threading rule of CLAUDE.md).

Another SOLIDWORKS can be solving too. Only a solver that is surely this call's
is ended: the SOLIDWORKS of the call started it, it is not one of those that ran
before, and it is the only new one. Any other is left to run, stuck or not (COM
pitfall #150).
"""

from __future__ import annotations

import ctypes
import os
import threading
import time
from collections.abc import Callable
from typing import Any, NamedTuple

from loguru import logger

from .session_owner import Process, process_times, process_tree, started_by

#: Seconds without progress before the solver is ended.
DEFAULT_STALL_SECONDS = 60.0
_STALL_VARIABLE = "SOLIDWORKS_MCP_SOLVER_STALL_SECONDS"
#: Seconds the call may take to return once its solver was ended (it took 1 to
#: 3) before it is cancelled.
RETURN_SECONDS = 15.0
#: Less than this in the whole window is no progress. A stuck solver used 0.03 s
#: of processor time a second and moved no data.
_CPU_SHARE = 0.1
_BYTES = 1_000_000
_PAGE_FAULTS = 5_000
_PROCESS_TERMINATE = 0x0001
_PROCESS_QUERY_LIMITED_INFORMATION = 0x1000


class Usage(NamedTuple):
    """What a solver has used since it started, and whose it is."""

    cpu_seconds: float
    io_bytes: int
    page_faults: int
    #: When it started; 0 when its process could not be read.
    created: int = 0
    #: Whether the SOLIDWORKS of this call started it.
    owned: bool = False


def stall_seconds() -> float:
    """The stall time from the environment; 0 turns the watch off."""
    try:
        return max(0.0, float(os.getenv(_STALL_VARIABLE, DEFAULT_STALL_SECONDS)))
    except ValueError:
        return DEFAULT_STALL_SECONDS


def solver_usage(
    owner: Process | None = None,
    win32: Any = None,
    times: Callable[[Any], tuple[int, float]] = process_times,
    tree: Callable[[], dict[int, tuple[int, str]]] = process_tree,
    started: Callable[[int, Process, Any], bool] = started_by,
) -> dict[int, Usage]:
    """What each running ``STAR.exe`` has used, by process id (empty off Windows).

    One whose process cannot be read is listed too, without a start time.

    Args:
        owner: The SOLIDWORKS whose solvers are ``owned``; None for nobody's.
        win32: ``(win32process, win32api)``; imported when None.
        times: Reads the start and the processor time from a process handle.
        tree: Lists every process with its parent and program name.
        started: Tells whether ``owner`` started a process.

    Raises:
        OSError: The processes could not be listed.
    """
    if win32 is None:
        try:
            import win32api
            import win32process
        except ImportError:
            return {}
        win32 = (win32process, win32api)
    process, api = win32
    found: dict[int, Usage] = {}
    processes = tree()
    for pid, (_parent, name) in processes.items():
        if name.lower() != "star.exe":
            continue
        try:
            handle = api.OpenProcess(_PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
            created, cpu_seconds = times(handle)
            io = process.GetProcessIoCounters(handle)
            found[pid] = Usage(
                cpu_seconds,
                io["ReadTransferCount"] + io["WriteTransferCount"],
                process.GetProcessMemoryInfo(handle)["PageFaultCount"],
                created,
                owner is not None and started(pid, owner, processes),
            )
        except Exception:  # another user's process, or one that just ended
            found[pid] = Usage(0.0, 0, 0)
    return found


def end_process(
    pid: int,
    created: int,
    win32api: Any = None,
    times: Callable[[Any], tuple[int, float]] = process_times,
) -> None:
    """End the process ``pid`` that started at ``created``, and no other.

    The start time is read from the very handle that ends it, so the process
    cannot change in between.

    Raises:
        OSError: That process is gone and another one has its id.
    """
    if win32api is None:
        import win32api as installed

        win32api = installed
    handle = win32api.OpenProcess(
        _PROCESS_TERMINATE | _PROCESS_QUERY_LIMITED_INFORMATION, False, pid
    )
    if times(handle)[0] != created:
        raise OSError(f"process {pid} is another one now")
    win32api.TerminateProcess(handle, 1)


def allow_cancel(allow: bool) -> None:
    """Let another thread cancel the COM calls of this one, or no longer."""
    windll = getattr(ctypes, "windll", None)
    if windll is None:
        return  # not on Windows: nothing to cancel
    ole32 = windll.ole32
    change = (
        ole32.CoEnableCallCancellation if allow else ole32.CoDisableCallCancellation
    )
    change(None)


def cancel_call(thread_id: int) -> None:
    """Give up on the COM call a thread waits in; it fails there as cancelled."""
    code = ctypes.windll.ole32.CoCancelCall(thread_id, 0)
    if code != 0:
        raise OSError(f"CoCancelCall answered 0x{code & 0xFFFFFFFF:08X}")


class SolverWatch:
    """End the solver a call started once it stops making progress.

    Use it as a context manager around ``RunAnalysis``; ``stopped`` then lists
    the process ids it ended, and ``cancelled`` says whether the call had to be
    cancelled after that.
    """

    def __init__(
        self,
        timeout: float,
        *,
        owner: Process | None = None,
        poll: float = 2.0,
        reader: Callable[[], dict[int, Usage]] | None = None,
        ender: Callable[[int, int], None] = end_process,
        canceller: Callable[[int], None] = cancel_call,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        """Set the stall time and the (replaceable) process and COM helpers.

        ``owner`` is the SOLIDWORKS the call runs in. Without it no solver can
        be told to be the call's, so none is ended.
        """
        self.timeout = timeout
        self.poll = min(poll, timeout / 4)
        self._reader = reader or (lambda: solver_usage(owner))
        self._ender = ender
        self._canceller = canceller
        self._clock = clock
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        #: Solvers from before the call (id: start time); None when unknown.
        self._before: dict[int, int] | None = None
        self._marks: dict[tuple[int, int], tuple[float, Usage]] = {}
        #: More than one solver appeared, so which one is the call's is unknown.
        self._ambiguous = False
        self._left: set[int] = set()
        self._caller = threading.get_native_id()
        self._ended_at = 0.0
        self.stopped: list[int] = []
        self.cancelled = False

    def __enter__(self) -> SolverWatch:
        """Note the solvers already running (not this call's) and start watching."""
        running = self._safe_read()
        if running is not None:
            self._before = {pid: usage.created for pid, usage in running.items()}
        self._caller = threading.get_native_id()
        allow_cancel(True)
        self._thread = threading.Thread(
            target=self._run, name="solidworks-solver-watch", daemon=True
        )
        self._thread.start()
        return self

    def __exit__(self, *_: Any) -> None:
        """Stop watching."""
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=2.0)
        allow_cancel(False)

    def _safe_read(self) -> dict[int, Usage] | None:
        try:
            return self._reader()
        except Exception as exc:
            logger.warning("Reading the solver's use failed: {}", exc)
            return None

    def _is_old(self, pid: int, usage: Usage) -> bool:
        """Whether this solver ran before the call.

        A known id is a new solver only with another start time.
        """
        born = (self._before or {}).get(pid)
        return born is not None and (not born or usage.created in (0, born))

    def _may_end(self, pid: int, usage: Usage) -> bool:
        """Whether a stuck solver is surely the one this call started."""
        if (
            self._before is not None
            and not self._ambiguous
            and usage.owned
            and usage.created
        ):
            return True
        if pid not in self._left:
            self._left.add(pid)
            logger.warning(
                "A Simulation solver (process {}) makes no progress, but it may not "
                "be the one this study started, so it was left alone",
                pid,
            )
        return False

    def _run(self) -> None:
        while not self._stop.wait(self.poll):
            self.check()

    def check(self) -> None:
        """One look: end the call's solver after ``timeout`` s without progress."""
        now = self._clock()
        if self.stopped and not self.cancelled:
            self._cancel_if_lost(now)
        solvers = {
            pid: usage
            for pid, usage in (self._safe_read() or {}).items()
            if pid not in self.stopped and not self._is_old(pid, usage)
        }
        if sum(usage.owned for usage in solvers.values()) > 1:
            self._ambiguous = True
        for pid, usage in solvers.items():
            key = (pid, usage.created)
            since, mark = self._marks.setdefault(key, (now, usage))
            if (
                usage.cpu_seconds - mark.cpu_seconds >= _CPU_SHARE * self.timeout
                or usage.io_bytes - mark.io_bytes >= _BYTES
                or usage.page_faults - mark.page_faults >= _PAGE_FAULTS
            ):
                self._marks[key] = (now, usage)
                continue
            if now - since < self.timeout or not self._may_end(pid, usage):
                continue
            if self._stop.is_set():
                return  # the call has returned
            logger.warning(
                "Ending the Simulation solver (process {}): no progress for {:.0f} s",
                pid,
                now - since,
            )
            try:
                self._ender(pid, usage.created)
            except Exception as exc:
                logger.warning("Ending the solver failed: {}", exc)
            else:
                self.stopped.append(pid)
                self._ended_at = now

    def _cancel_if_lost(self, now: float) -> None:
        """Cancel the call when it did not return after its solver was ended."""
        if now - self._ended_at < RETURN_SECONDS or self._stop.is_set():
            return
        logger.warning("SOLIDWORKS did not return from the solve; cancelling the call")
        try:
            self._canceller(self._caller)
        except Exception as exc:
            logger.warning("Cancelling the call failed: {}", exc)
        else:
            self.cancelled = True


def run_watched(
    run: Callable[[], Any],
    watch: Callable[[float], SolverWatch] = SolverWatch,
) -> tuple[Any, bool]:
    """Call ``run`` (``RunAnalysis``), and once more if its solver got stuck.

    Returns:
        tuple[Any, bool]: What ``run`` returned, and whether it took a second
        start.

    Raises:
        RuntimeError: The solver got stuck both times.
    """
    seconds = stall_seconds()
    if seconds <= 0:
        return run(), False
    for again in (False, True):
        with watch(seconds) as guard:
            try:
                code = run()
            except Exception:
                if not guard.stopped:
                    raise
        if not guard.stopped:
            return code, again
    raise RuntimeError(
        "SOLIDWORKS' solver stopped making progress twice "
        f"(nothing for {seconds:.0f} s each time), so the server ended it. "
        "SOLIDWORKS and the model are as before. Save the model, then run the "
        "study again; if it happens again, restart SOLIDWORKS."
    )
