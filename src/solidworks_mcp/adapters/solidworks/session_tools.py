"""Selection and process helpers for the connected SolidWorks instance."""

from __future__ import annotations

import ctypes
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import PureWindowsPath
from typing import Any

from .. import sw_type_info


def selection_count(model: Any) -> int:
    """Count entities across all selection marks."""
    manager = sw_type_info.flagged(model.SelectionManager, "ISelectionMgr")
    return manager.GetSelectedObjectCount2(-1)


def clear_model_selection(model: Any) -> None:
    """Clear all marks and refuse to continue if anything remains."""
    sw_type_info.flagged(model, "IModelDoc2").ClearSelection2(True)
    count = selection_count(model)
    if count != 0:
        raise RuntimeError(f"Selection did not clear (remaining count: {count})")


class _Counters(ctypes.Structure):
    """Windows PROCESS_MEMORY_COUNTERS_EX, including private commit."""

    _fields_ = [
        ("cb", ctypes.c_uint32),
        ("PageFaultCount", ctypes.c_uint32),
        ("PeakWorkingSetSize", ctypes.c_size_t),
        ("WorkingSetSize", ctypes.c_size_t),
        ("quotas", ctypes.c_size_t * 4),
        ("PagefileUsage", ctypes.c_size_t),
        ("PeakPagefileUsage", ctypes.c_size_t),
        ("PrivateUsage", ctypes.c_size_t),
    ]


@contextmanager
def _process(api: Any, pid: int) -> Iterator[Any]:
    """Close the query handle even when a process disappears."""
    handle = api.OpenProcess(0x1000, False, pid)
    try:
        yield handle
    finally:
        handle.Close()


def _find_pid(api: Any, process: Any) -> int | None:
    """Use a name match only when a single instance is identifiable."""
    matches = []
    for pid in process.EnumProcesses():
        try:
            with _process(api, pid) as handle:
                path = process.GetModuleFileNameEx(handle, 0)
        except Exception:
            # System processes may deny access or exit during enumeration.
            continue
        if PureWindowsPath(path).name.lower() == "sldworks.exe":
            matches.append(pid)
    return matches[0] if len(matches) == 1 else None


def process_memory(pid: int | None) -> tuple[int | None, float | None, float | None]:
    """Return PID, working set and private memory in binary MB."""
    import win32api
    import win32process

    pid = pid or _find_pid(win32api, win32process)
    if not pid:
        return None, None, None
    counters = _Counters()
    counters.cb = ctypes.sizeof(counters)
    try:
        with _process(win32api, pid) as handle:
            ok = ctypes.windll.psapi.GetProcessMemoryInfo(
                ctypes.c_void_p(int(handle)), ctypes.byref(counters), counters.cb
            )
    except Exception:
        ok = False
    if not ok:
        return pid, None, None
    return pid, counters.WorkingSetSize / 2**20, counters.PrivateUsage / 2**20
