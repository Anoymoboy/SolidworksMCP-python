"""Which SolidWorks process is ours, and one client at a time in it.

Several MCP clients (Claude and Codex, say) can share one SolidWorks. Each has
its own server, so nothing in one server sees the calls of another. Two things
here keep them apart:

- :func:`exclusive` holds a Windows mutex named after the SolidWorks process
  while a client's call runs. A second client waits, then gives up without
  having touched SolidWorks. Windows frees the mutex when its holder dies.
- :class:`Process` names a process by its id *and* start time. Windows gives
  the id of an ended process to the next one, so an id alone can come to mean
  another program. :func:`started_by` says whether one process started another.

What cannot be read counts as "not ours". Only process handles are used here,
never a SolidWorks object, so the watch threads may call these functions.
"""

from __future__ import annotations

import ctypes
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from typing import Any, NamedTuple

from loguru import logger

from ..base import AdapterResult, AdapterResultStatus

#: Metadata key of a refusal because another client has the session.
SESSION_BUSY = "session_busy"
#: Seconds a call waits for another client's call to end.
WAIT_SECONDS = 30.0
_QUERY_LIMITED_INFORMATION = 0x1000
_WAIT_ABANDONED = 0x80
_WAIT_TIMEOUT = 0x102


class SessionBusyError(RuntimeError):
    """This client may not use SolidWorks now; nothing was done."""

    def __init__(self, reason: str) -> None:
        """``reason`` follows a fixed start, which the error classifier reads."""
        super().__init__(f"SolidWorks session busy: {reason} Nothing was done.")


class Process(NamedTuple):
    """One process: its id and when it started (a Windows FILETIME)."""

    pid: int
    created: int


def busy_result(operation: str, error: SessionBusyError) -> AdapterResult[Any]:
    """The reply of a call that was refused for ``error``."""
    return AdapterResult(
        status=AdapterResultStatus.ERROR,
        error=f"Error in {operation}: {error}",
        execution_time=0.0,
        metadata={SESSION_BUSY: True},
    )


def process_times(handle: Any) -> tuple[int, float]:
    """When a process started (FILETIME) and the processor seconds it used.

    Asked of Windows itself: ``win32process.GetProcessTimes`` also builds the
    start and end dates, which nothing here needs.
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
    return created.value, (kernel.value + user.value) / 1e7


def started_at(pid: int) -> int:
    """When process ``pid`` started; 0 when that cannot be read."""
    try:
        import win32api

        handle = win32api.OpenProcess(_QUERY_LIMITED_INFORMATION, False, pid)
        return process_times(handle)[0]
    except Exception:  # another user's process, or one that just ended
        return 0


def identify(pid: Any) -> Process:
    """The process SolidWorks says it is.

    Raises:
        SessionBusyError: It gave no id, or the process could not be read.
    """
    created = started_at(pid) if isinstance(pid, int) and pid > 0 else 0
    if not created:
        raise SessionBusyError(
            f"it could not be told which SolidWorks process this is (got {pid!r}), "
            "so another client's work could be disturbed. Close any dialog in "
            "SolidWorks and try again; if that does not help, restart this server."
        )
    return Process(pid, created)


def still_runs(process: Process) -> bool:
    """Whether ``process`` runs, and its id was not given to another one."""
    return started_at(process.pid) == process.created


class _Entry(ctypes.Structure):
    """Windows PROCESSENTRY32W."""

    _fields_ = [
        ("size", ctypes.c_uint32),
        ("usage", ctypes.c_uint32),
        ("pid", ctypes.c_uint32),
        ("heap", ctypes.c_size_t),
        ("module", ctypes.c_uint32),
        ("threads", ctypes.c_uint32),
        ("parent", ctypes.c_uint32),
        ("priority", ctypes.c_int32),
        ("flags", ctypes.c_uint32),
        ("name", ctypes.c_wchar * 260),
    ]


def process_tree() -> dict[int, tuple[int, str]]:
    """Every process: its parent's id and its program name.

    Raises:
        OSError: Windows gave no list. An empty one would read as "none runs".
    """
    kernel32 = ctypes.windll.kernel32
    kernel32.CreateToolhelp32Snapshot.restype = ctypes.c_void_p
    snapshot = ctypes.c_void_p(kernel32.CreateToolhelp32Snapshot(2, 0))
    entry = _Entry(size=ctypes.sizeof(_Entry))
    found: dict[int, tuple[int, str]] = {}
    more = kernel32.Process32FirstW(snapshot, ctypes.byref(entry))
    while more:
        found[entry.pid] = (entry.parent, entry.name)
        more = kernel32.Process32NextW(snapshot, ctypes.byref(entry))
    kernel32.CloseHandle(snapshot)
    if not found:
        raise OSError("Windows did not list the processes")
    return found


def started_by(
    pid: int,
    owner: Process,
    tree: Mapping[int, tuple[int, str]],
    started: Callable[[int], int] = started_at,
) -> bool:
    """Whether ``owner`` started process ``pid``, directly or through others.

    Windows keeps the parent's id after the parent ended, so a parent younger
    than its child is another process with a reused id.
    """
    born = started(pid)
    while born:
        parent = tree.get(pid, (0, ""))[0]
        parent_born = started(parent) if parent and parent != pid else 0
        if not parent_born or parent_born > born:
            return False
        if parent == owner.pid:
            return parent_born == owner.created
        pid, born = parent, parent_born
    return False


@contextmanager
def exclusive(
    owner: Process, wait: float | None = None, event: Any = None
) -> Iterator[None]:
    """Hold the SolidWorks process ``owner`` for the calls in this block.

    The same thread may enter again. Other clients wait for ``wait`` seconds
    (default ``WAIT_SECONDS``). An error in the block, and the death of this
    process, release the session too.

    Raises:
        SessionBusyError: Another client kept it that long, or Windows refused
            the mutex, so that it is not known whether there is another one.
    """
    if event is None:
        import win32event

        event = win32event
    wait = WAIT_SECONDS if wait is None else wait
    name = f"Global\\SolidWorksMCP-{owner.pid}-{owner.created}"
    try:
        mutex = event.CreateMutex(None, False, name)
        answer = event.WaitForSingleObject(mutex, int(wait * 1000))
    except Exception as exc:
        raise SessionBusyError(
            f"Windows refused the lock that keeps clients apart ({exc})."
        ) from exc
    if answer == _WAIT_TIMEOUT:
        mutex.Close()
        raise SessionBusyError(
            f"another client is using SolidWorks (process {owner.pid}) and was not "
            f"done within {wait:.0f} s. Wait until it has finished, then repeat "
            "the call."
        )
    if answer == _WAIT_ABANDONED:
        logger.warning(
            "A client ended in the middle of a SolidWorks call; its step may be "
            "half done"
        )
    try:
        yield
    finally:
        try:
            event.ReleaseMutex(mutex)
        finally:
            mutex.Close()
