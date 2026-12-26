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
"""

from __future__ import annotations

import ctypes
import os
import threading
import time
from collections.abc import Callable
from typing import Any, NamedTuple

from loguru import logger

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
    """What a process has used since it started."""

    cpu_seconds: float
    io_bytes: int
    page_faults: int


def stall_seconds() -> float:
    """The stall time from the environment; 0 turns the watch off."""
    try:
        return max(0.0, float(os.getenv(_STALL_VARIABLE, DEFAULT_STALL_SECONDS)))
    except ValueError:
        return DEFAULT_STALL_SECONDS


def _cpu_seconds(handle: Any) -> float:
    """Processor time a process has used.

    Asked of Windows itself: ``win32process.GetProcessTimes`` also builds the
    start date, which needs ``win32timezone``, and not every install has it.
    """
    created, ended, kernel, user = (ctypes.c_uint64() for _ in range(4))
    if not ctypes.windll.kernel32.GetProcessTimes(
        ctypes.c_void_p(int(handle)),
        ctypes.byref(created),
        ctypes.byref(ended),
        ctypes.byref(kernel),
        ctypes.byref(user),
    ):
        raise OSError("GetProcessTimes failed")
    return (kernel.value + user.value) / 1e7


def solver_usage(
    win32: Any = None, cpu_seconds: Callable[[Any], float] = _cpu_seconds
) -> dict[int, Usage]:
    """What each running ``STAR.exe`` has used, by process id (empty off Windows).

    Args:
        win32: ``(win32process, win32api)``; imported when None.
        cpu_seconds: Reads the processor time from a process handle.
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
    for pid in process.EnumProcesses():
        try:
            handle = api.OpenProcess(_PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
            path = process.GetModuleFileNameEx(handle, 0)
        except Exception:  # another user's process, or one that just ended
            continue
        if os.path.basename(path.replace("\\", "/")).lower() != "star.exe":
            continue
        io = process.GetProcessIoCounters(handle)
        found[pid] = Usage(
            cpu_seconds(handle),
            io["ReadTransferCount"] + io["WriteTransferCount"],
            process.GetProcessMemoryInfo(handle)["PageFaultCount"],
        )
    return found


def end_process(pid: int, win32api: Any = None) -> None:
    """End one process by id."""
    if win32api is None:
        import win32api
    win32api.TerminateProcess(win32api.OpenProcess(_PROCESS_TERMINATE, False, pid), 1)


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
    """End a solver that appears during a call and then stops making progress.

    Use it as a context manager around ``RunAnalysis``; ``stopped`` then lists
    the process ids it ended, and ``cancelled`` says whether the call had to be
    cancelled after that.
    """

    def __init__(
        self,
        timeout: float,
        *,
        poll: float = 2.0,
        reader: Callable[[], dict[int, Usage]] = solver_usage,
        ender: Callable[[int], None] = end_process,
        canceller: Callable[[int], None] = cancel_call,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        """Set the stall time and the (replaceable) process and COM helpers."""
        self.timeout = timeout
        self.poll = min(poll, timeout / 4)
        self._reader = reader
        self._ender = ender
        self._canceller = canceller
        self._clock = clock
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._before: set[int] = set()
        self._marks: dict[int, tuple[float, Usage]] = {}
        self._caller = threading.get_native_id()
        self._ended_at = 0.0
        self.stopped: list[int] = []
        self.cancelled = False

    def __enter__(self) -> SolverWatch:
        """Note the solvers already running (not this call's) and start watching."""
        self._before = set(self._safe_read())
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

    def _safe_read(self) -> dict[int, Usage]:
        try:
            return self._reader()
        except Exception as exc:
            logger.warning("Reading the solver's use failed: {}", exc)
            return {}

    def _run(self) -> None:
        while not self._stop.wait(self.poll):
            self.check()

    def check(self) -> None:
        """One look: end each solver without progress for ``timeout`` seconds."""
        now = self._clock()
        if self.stopped and not self.cancelled:
            self._cancel_if_lost(now)
        for pid, usage in self._safe_read().items():
            if pid in self._before or pid in self.stopped:
                continue
            since, mark = self._marks.setdefault(pid, (now, usage))
            if (
                usage.cpu_seconds - mark.cpu_seconds >= _CPU_SHARE * self.timeout
                or usage.io_bytes - mark.io_bytes >= _BYTES
                or usage.page_faults - mark.page_faults >= _PAGE_FAULTS
            ):
                self._marks[pid] = (now, usage)
                continue
            if now - since < self.timeout:
                continue
            logger.warning(
                "Ending the Simulation solver (process {}): no progress for {:.0f} s",
                pid,
                now - since,
            )
            try:
                self._ender(pid)
            except Exception as exc:
                logger.warning("Ending the solver failed: {}", exc)
            else:
                self.stopped.append(pid)
                self._ended_at = now

    def _cancel_if_lost(self, now: float) -> None:
        """Cancel the call when it did not return after its solver was ended."""
        if now - self._ended_at < RETURN_SECONDS:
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
