"""Windows process memory reads with fake handles."""

import ctypes
import sys
from types import SimpleNamespace
from unittest.mock import MagicMock

from solidworks_mcp.adapters.solidworks.session_tools import process_memory


def test_process_memory(monkeypatch):
    handles = []

    def open_process(access, inherit, pid):
        if pid == 1:
            raise OSError("denied")
        handle = MagicMock()
        handle.__int__.return_value = pid
        handles.append(handle)
        return handle

    def read(handle, ptr, size):
        assert size == ctypes.sizeof(ptr._obj)
        ptr._obj.WorkingSetSize = 3 * 2**20
        ptr._obj.PrivateUsage = 5 * 2**20
        return handle.value == 3

    process = SimpleNamespace(
        EnumProcesses=lambda: [1, 2, 3],
        GetModuleFileNameEx=lambda h, _: "other.exe" if int(h) == 2 else "SLDWORKS.EXE",
    )
    monkeypatch.setitem(
        sys.modules, "win32api", SimpleNamespace(OpenProcess=open_process)
    )
    monkeypatch.setitem(sys.modules, "win32process", process)
    monkeypatch.setattr(
        ctypes,
        "windll",
        SimpleNamespace(psapi=SimpleNamespace(GetProcessMemoryInfo=read)),
        raising=False,
    )
    assert process_memory(None) == (3, 3.0, 5.0)
    process.EnumProcesses = lambda: [3, 4]
    assert process_memory(None) == (None, None, None)
    assert process_memory(3) == (3, 3.0, 5.0)
    assert process_memory(1) == (1, None, None)
    assert process_memory(4) == (4, None, None)
    for handle in handles:
        handle.Close.assert_called_once_with()
