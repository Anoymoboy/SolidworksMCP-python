"""Restarting SolidWorks: the refusal, the close/start waits and the reopen."""

import sys
import threading
from contextlib import contextmanager, nullcontext
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest

from solidworks_mcp.adapters.base import AdapterResult, AdapterResultStatus
from solidworks_mcp.adapters.solidworks import session_restart as sr
from solidworks_mcp.adapters.solidworks.session_owner import SessionBusyError


def test_process_alive(monkeypatch):
    handle = Mock()
    api = SimpleNamespace(OpenProcess=Mock(return_value=handle))
    proc = SimpleNamespace(GetExitCodeProcess=Mock(return_value=259))
    monkeypatch.setitem(sys.modules, "win32api", api)
    monkeypatch.setitem(sys.modules, "win32process", proc)
    assert sr.process_alive(7)
    api.OpenProcess.assert_called_with(0x1000, False, 7)
    handle.Close.assert_called_once()
    proc.GetExitCodeProcess.return_value = 0
    assert not sr.process_alive(7)
    api.OpenProcess.side_effect = OSError("gone")
    assert not sr.process_alive(7)


def test_running_pids(monkeypatch):
    handles = {pid: Mock() for pid in (4, 5, 6, 7)}

    def open_process(_access, _inherit, pid):
        if pid == 3:
            raise OSError("access denied")
        return handles[pid]

    paths = {
        4: "C:\\SW\\SLDWORKS.exe",
        5: "C:\\Windows\\explorer.exe",
        7: "D:\\other\\sldworks.EXE",
    }

    def module(handle, _index):
        pid = next(k for k, v in handles.items() if v is handle)
        if pid == 6:
            raise OSError("exited")
        return paths[pid]

    monkeypatch.setitem(
        sys.modules, "win32api", SimpleNamespace(OpenProcess=open_process)
    )
    monkeypatch.setitem(
        sys.modules,
        "win32process",
        SimpleNamespace(
            EnumProcesses=lambda: [3, 4, 5, 6, 7], GetModuleFileNameEx=module
        ),
    )
    assert sr.running_pids() == {4, 7}
    assert all(h.Close.called for h in handles.values())


def test_solidworks_running_and_terminate(monkeypatch):
    monkeypatch.setattr(sr, "running_pids", lambda: {3})
    assert sr.solidworks_running()
    monkeypatch.setattr(sr, "running_pids", set)
    assert not sr.solidworks_running()
    handle = Mock()
    api = SimpleNamespace(
        OpenProcess=Mock(return_value=handle), TerminateProcess=Mock()
    )
    monkeypatch.setitem(sys.modules, "win32api", api)
    sr.terminate(9)
    api.OpenProcess.assert_called_with(1, False, 9)
    api.TerminateProcess.assert_called_with(handle, 1)
    handle.Close.assert_called_once()


def test_executable_launch_and_settle(monkeypatch):
    folder = "C:\\Program Files\\SOLIDWORKS Corp\\SOLIDWORKS"
    assert sr.executable(folder) == folder + "\\SLDWORKS.exe"
    assert sr.executable(folder + "\\SLDWORKS.EXE") == folder + "\\SLDWORKS.EXE"
    popen = Mock()
    monkeypatch.setattr(sr.subprocess, "Popen", popen)
    sr.launch(folder + "\\SLDWORKS.exe")
    args, kwargs = popen.call_args
    assert args == ([folder + "\\SLDWORKS.exe"],)
    assert kwargs["cwd"] == folder and kwargs["close_fds"]
    monkeypatch.delenv("SOLIDWORKS_MCP_RESTART_SETTLE_SECONDS", raising=False)
    assert sr.settle_seconds() == 5.0
    for raw, expected in (("2.5", 2.5), ("-1", 0.0), ("soon", 5.0)):
        monkeypatch.setenv("SOLIDWORKS_MCP_RESTART_SETTLE_SECONDS", raw)
        assert sr.settle_seconds() == expected


def _doc(title, path, kind=1, visible=True, dirty=False):
    return SimpleNamespace(
        GetTitle=lambda: title,
        GetPathName=lambda: path,
        GetType=lambda: kind,
        Visible=visible,
        GetSaveFlag=lambda: dirty,
    )


def test_inventory_and_reopen_order(monkeypatch):
    monkeypatch.setattr(sr._sw_type_info, "flagged", lambda obj, _name: obj)
    docs = [
        _doc("arm.SLDASM", "C:\\w\\arm.SLDASM", 2),
        _doc("link.SLDPRT", "C:\\w\\link.SLDPRT", visible=False),
        _doc("Part1", "", 1, dirty=True),
        _doc("arm.SLDDRW", "C:\\w\\arm.SLDDRW", 3),
        _doc("odd", "C:\\w\\odd.x", 9),
    ]
    app = SimpleNamespace(
        ActiveDoc=docs[0],
        GetDocuments=lambda: docs,
        GetDocumentCount=lambda: 5,
        GetProcessID=lambda: 42,
        GetExecutablePath=lambda: "C:\\SW",
    )
    state = sr.inventory(app)
    assert state["pid"] == 42 and state["exe"] == "C:\\SW\\SLDWORKS.exe"
    rows = state["documents"]
    assert [r["type"] for r in rows] == [
        "Assembly",
        "Part",
        "Part",
        "Drawing",
        "Unknown",
    ]
    assert [r["active"] for r in rows] == [True, False, False, False, False]
    assert [r["unsaved"] for r in rows] == [False, False, True, False, False]
    assert [r["title"] for r in sr.reopen_order(rows)] == [
        "arm.SLDDRW",
        "odd",
        "arm.SLDASM",
    ]
    app.ActiveDoc = None
    assert not any(r["active"] for r in sr.inventory(app)["documents"])


@pytest.mark.parametrize("count", [1, 2])
def test_inventory_counts_loaded_components_either_way(monkeypatch, count):
    """A part an assembly loaded has no window; the count may leave it out."""
    app = _app(
        monkeypatch,
        [
            _doc("arm", "C:\\w\\arm.SLDASM", 2),
            _doc("link", "C:\\w\\link.SLDPRT", visible=False),
        ],
        GetDocumentCount=count,
    )
    assert len(sr.inventory(app)["documents"]) == 2


def test_inventory_of_an_empty_session(monkeypatch):
    app = _app(monkeypatch, [], ActiveDoc=None, GetDocuments=lambda: None)
    assert sr.inventory(app)["documents"] == []


def _app(monkeypatch, docs, **changes):
    monkeypatch.setattr(sr._sw_type_info, "flagged", lambda obj, _name: obj)
    members = {
        "ActiveDoc": docs[0] if docs else None,
        "GetDocuments": lambda: tuple(docs),
        "GetDocumentCount": lambda: len(docs),
        "GetProcessID": lambda: 7,
        "GetExecutablePath": lambda: "C:\\SW",
        **changes,
    }
    return SimpleNamespace(**members)


def _raises():
    raise RuntimeError("busy")


_ARM = "C:\\w\\arm.SLDPRT"


@pytest.mark.parametrize(
    ("changes", "reason"),
    [
        ({"ActiveDoc": _doc("edited", "C:\\w\\edited.SLDPRT", dirty=True)}, "edited"),
        ({"ActiveDoc": _doc("Part9", "", dirty=True)}, "Part9"),
        ({"ActiveDoc": _doc(None, None)}, "active document"),
        ({"GetDocuments": lambda: None}, "active document"),
        ({"GetDocuments": lambda: None, "ActiveDoc": None}, "lists 0"),
        ({"GetDocumentCount": lambda: 2}, "counts 2"),
        ({"GetDocumentCount": lambda: 0}, "counts 0"),
        ({"GetDocumentCount": lambda: None}, "GetDocumentCount"),
        ({"GetDocumentCount": _raises}, "GetDocumentCount"),
        ({"GetDocuments": lambda: (_doc("arm", _ARM), None)}, "could not be read"),
    ],
)
@pytest.mark.asyncio
async def test_a_contradictory_inventory_stops_the_restart(
    monkeypatch, clock, changes, reason
):
    adapter = Harness([])
    adapter.swApp = app = _app(
        monkeypatch, [_doc("arm", _ARM)], ExitApp=Mock(), **changes
    )
    result = await adapter.restart_solidworks()
    assert result.is_error and "Restart refused: " in result.error
    assert reason in result.error
    app.ExitApp.assert_not_called()
    sr.terminate.assert_not_called()
    assert adapter.swApp is app and adapter.currentModel == "x"


@pytest.mark.parametrize(
    ("member", "value"),
    [
        ("GetSaveFlag", lambda: None),
        ("GetSaveFlag", _raises),
        ("GetPathName", lambda: None),
        ("GetTitle", _raises),
        ("GetType", lambda: None),
        ("Visible", None),
    ],
)
@pytest.mark.asyncio
async def test_an_unreadable_document_stops_the_restart(
    monkeypatch, clock, member, value
):
    """A save flag that could not be read used to count as saved."""
    broken = _doc("link", "C:\\w\\link.SLDPRT")
    setattr(broken, member, value)
    adapter = Harness([])
    adapter.swApp = app = _app(monkeypatch, [_doc("arm", _ARM), broken], ExitApp=Mock())
    result = await adapter.restart_solidworks()
    assert result.is_error and "Restart refused: " in result.error
    assert member in result.error
    app.ExitApp.assert_not_called()


class Harness(sr.SolidWorksSessionRestartMixin):
    def __init__(self, documents, reattach=(True,)):
        self.swApp = SimpleNamespace(
            ExitApp=Mock(side_effect=RuntimeError("server went away")),
            StartupProcessCompleted=True,
            GetProcessID=lambda: 99,
        )
        self.currentModel = self.currentSketch = self.currentSketchManager = "x"
        self._reattach_thread_id = None
        self._exclusive_session = nullcontext
        self._reset_sketch_entity_registry = Mock()
        self.is_connected = Mock(return_value=True)
        self.documents = documents
        self.next_app = SimpleNamespace(
            StartupProcessCompleted=True, GetProcessID=lambda: 99
        )
        answers = iter(reattach)

        def bind():
            ok = next(answers, True)
            if ok:
                self.swApp = self.next_app
            return ok

        self._session_coordinator = SimpleNamespace(reattach=bind)
        self.open_model = AsyncMock(
            side_effect=lambda path: AdapterResult(
                status=AdapterResultStatus.ERROR
                if "bad" in path
                else AdapterResultStatus.SUCCESS,
                error="Failed to open model" if "bad" in path else None,
            )
        )

    def _attempt(self, fn, default=None):
        try:
            return fn()
        except Exception:
            return default

    def _handle_com_operation(self, name, fn):
        try:
            return AdapterResult(status=AdapterResultStatus.SUCCESS, data=fn())
        except Exception as exc:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=str(exc))


def _row(title, path, active=False, unsaved=False, window=True):
    return {
        "title": title,
        "path": path,
        "type": "Part",
        "window": window,
        "unsaved": unsaved,
        "active": active,
    }


@pytest.fixture
def clock(monkeypatch):
    """A clock that moves 1 s per reading, with no real sleeping."""
    now = {"t": 0.0}

    def tick():
        now["t"] += 1.0
        return now["t"]

    monkeypatch.setattr(sr.time, "monotonic", tick)
    monkeypatch.setattr(sr.asyncio, "sleep", AsyncMock())
    monkeypatch.setattr(sr.os.path, "isfile", lambda _p: True)
    monkeypatch.setattr(sr, "launch", Mock())
    pids = iter([{7}, set()])
    monkeypatch.setattr(sr, "running_pids", lambda: next(pids, set()))
    monkeypatch.setattr(sr, "terminate", Mock())
    monkeypatch.setenv("SOLIDWORKS_MCP_HEADLESS", "1")
    monkeypatch.setenv("SOLIDWORKS_MCP_RESTART_SETTLE_SECONDS", "0")
    return now


def _inventory(monkeypatch, documents):
    monkeypatch.setattr(
        sr,
        "inventory",
        lambda _app: {"pid": 7, "exe": "C:\\SW\\SLDWORKS.exe", "documents": documents},
    )
    monkeypatch.setattr(sr._sw_type_info, "flagged", lambda obj, _name: obj)


@pytest.mark.asyncio
async def test_refusals(monkeypatch, clock):
    adapter = Harness([])
    adapter.is_connected.return_value = False
    assert (await adapter.restart_solidworks()).error == "Not connected to SolidWorks"
    adapter.is_connected.return_value = True
    monkeypatch.setattr(
        sr, "inventory", Mock(side_effect=RuntimeError("COM error in inventory"))
    )
    monkeypatch.setattr(sr._sw_type_info, "flagged", lambda obj, _name: obj)
    assert "COM error" in (await adapter.restart_solidworks()).error
    unsaved = [_row("Part1", "", unsaved=True), _row("a", "C:\\a.sldprt")]
    _inventory(monkeypatch, unsaved)
    refused = await adapter.restart_solidworks()
    assert refused.error.startswith("Restart refused: 1 document(s) have unsaved")
    assert refused.data == {"unsaved": [unsaved[0]]}
    adapter.swApp.ExitApp.assert_not_called()
    _inventory(monkeypatch, [])
    monkeypatch.setattr(sr.os.path, "isfile", lambda _p: False)
    assert "does not exist" in (await adapter.restart_solidworks()).error
    monkeypatch.setattr(sr.os.path, "isfile", lambda _p: True)
    monkeypatch.setattr(sr, "running_pids", lambda: {7, 12, 8})
    crowded = await adapter.restart_solidworks()
    assert crowded.error.startswith(
        "Restart refused: 2 other SolidWorks process(es) running (8, 12)"
    )
    assert crowded.data == {"other_instances": [8, 12]}
    adapter.swApp.ExitApp.assert_not_called()


@pytest.mark.asyncio
async def test_the_session_is_held_until_solidworks_is_gone(monkeypatch, clock):
    """Another client cannot open a document that the restart never saw."""
    _inventory(monkeypatch, [])
    adapter = Harness([])
    held = []

    @contextmanager
    def session():
        held.append("held")
        try:
            yield
        finally:
            held.append("free")

    adapter._exclusive_session = session
    alive = iter([True, False])
    monkeypatch.setattr(
        sr, "process_alive", lambda _pid: held.append("alive?") or next(alive)
    )
    monkeypatch.setattr(sr, "launch", lambda _exe: held.append("started"))
    assert (await adapter.restart_solidworks()).is_success
    assert held == ["held", "alive?", "alive?", "free", "started"]


@pytest.mark.asyncio
async def test_a_restart_waits_for_the_other_client(clock):
    adapter = Harness([])
    app = adapter.swApp

    def busy():
        raise SessionBusyError("another client is using SolidWorks.")

    adapter._exclusive_session = busy
    result = await adapter.restart_solidworks()
    assert "SolidWorks session busy" in result.error
    assert result.metadata == {"session_busy": True}
    app.ExitApp.assert_not_called()


@pytest.mark.asyncio
async def test_close_and_start_timeouts(monkeypatch, clock):
    _inventory(monkeypatch, [])
    monkeypatch.setattr(sr, "process_alive", lambda _pid: True)
    monkeypatch.setattr(sr, "CLOSE_GRACE_SECONDS", 2.0)
    adapter = Harness([])
    stuck = await adapter.restart_solidworks(timeout_seconds=30)
    assert "did not close within 30 s, even when ended" in stuck.error
    assert stuck.data == {"pid": 7}
    sr.terminate.assert_called_once_with(7)
    assert adapter.swApp is None and adapter.currentModel is None
    # "the next call reconnects" holds only if the adapter may attach again.
    assert adapter._reattach_thread_id == threading.get_ident()
    adapter._reset_sketch_entity_registry.assert_called_once()
    monkeypatch.setattr(sr, "process_alive", lambda _pid: False)
    adapter = Harness([], reattach=[False] * 10)
    late = await adapter.restart_solidworks(timeout_seconds=3)
    assert "did not start again within 3 s" in late.error
    assert adapter._reattach_thread_id == threading.get_ident()
    assert late.data == {"closed_pid": 7}
    sr.launch.assert_called_with("C:\\SW\\SLDWORKS.exe")


@pytest.mark.asyncio
async def test_restart_reopens_active_last(monkeypatch, clock):
    rows = [
        _row("arm", "C:\\arm.sldasm", active=True),
        _row("hidden", "C:\\hidden.sldprt", window=False),
        _row("bad", "C:\\bad.sldprt"),
        _row("ok", "C:\\ok.sldprt"),
    ]
    _inventory(monkeypatch, rows)
    alive = iter([True, False])
    monkeypatch.setattr(sr, "process_alive", lambda _pid: next(alive))
    monkeypatch.setenv("SOLIDWORKS_MCP_RESTART_SETTLE_SECONDS", "2")
    adapter = Harness(rows, reattach=[False, True])
    app = adapter.swApp
    states = iter([False, True])

    class Starting:
        GetProcessID = staticmethod(lambda: 99)
        StartupProcessCompleted = property(lambda _s: next(states))

    adapter.next_app = Starting()
    result = await adapter.restart_solidworks()
    app.ExitApp.assert_called_once()
    data = result.data
    assert data["old_pid"] == 7 and data["new_pid"] == 99
    assert [d["title"] for d in data["reopened"]] == ["ok", "arm"]
    assert data["failed"] == [
        {
            "title": "bad",
            "path": "C:\\bad.sldprt",
            "type": "Part",
            "error": "Failed to open model",
        }
    ]
    assert data["active_document"] == "arm" and data["documents_before"] == 4
    assert not data["forced_close"] and not data["started_by_another_client"]
    sr.asyncio.sleep.assert_any_await(2.0)
    sr.launch.assert_called_once()


@pytest.mark.asyncio
async def test_restart_without_reopen_and_slow_startup(monkeypatch, clock):
    rows = [_row("arm", "C:\\bad.sldasm", active=True)]
    _inventory(monkeypatch, rows)
    monkeypatch.setattr(sr, "process_alive", lambda _pid: False)
    adapter = Harness(rows)
    adapter.next_app = SimpleNamespace(
        StartupProcessCompleted=False, GetProcessID=lambda: 5
    )
    # Another client starts SolidWorks first: that copy is used and shown.
    monkeypatch.setattr(sr, "running_pids", Mock(side_effect=[{7}, {55}]))
    monkeypatch.setenv("SOLIDWORKS_MCP_HEADLESS", "")
    result = await adapter.restart_solidworks(reopen=False, timeout_seconds=4)
    assert result.data["reopened"] == [] and result.data["active_document"] is None
    assert result.data["started_by_another_client"]
    assert adapter.swApp.Visible is True
    sr.launch.assert_not_called()
    adapter.open_model.assert_not_awaited()
    monkeypatch.setattr(sr, "running_pids", lambda: {7})
    failed = await Harness(rows).restart_solidworks()
    assert failed.data["active_document"] is None
    assert failed.data["failed"][0]["title"] == "arm"
