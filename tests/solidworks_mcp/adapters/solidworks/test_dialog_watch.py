"""Tests for the watch that closes unanswered SolidWorks dialogs."""

from __future__ import annotations

import sys
import time
from types import SimpleNamespace

import pytest

from solidworks_mcp.adapters.solidworks import dialog_watch
from solidworks_mcp.adapters.solidworks.dialog_watch import (
    Dialog,
    DialogWatch,
    close_dialog,
    collect_closed_dialogs,
    note_closed_dialog,
    solidworks_dialogs,
    timeout_seconds,
)


class _Gui:
    """A fake win32gui with a SolidWorks dialog, its frame and other windows."""

    def __init__(self) -> None:
        # hwnd -> (class, text, visible, owner, enabled, pid, children)
        self.windows = {
            1: ("Afx:frame", "SOLIDWORKS", True, 0, False, 10, []),
            2: ("#32770", "SOLIDWORKS", True, 1, True, 10, [21, 22, 23, 24]),
            3: ("#32770", "Other app", True, 4, True, 20, []),
            4: ("Frame", "Other", True, 0, False, 20, []),
            5: ("#32770", "Modeless", True, 6, True, 10, []),
            6: ("Afx:other", "", True, 0, True, 10, []),
            7: ("#32770", "Hidden", False, 1, True, 10, []),
            8: ("#32770", "Unowned", True, 0, True, 10, []),
            21: ("Button", "&Yes", True, 0, True, 10, []),
            22: ("Button", "&Cancel", True, 0, True, 10, []),
            23: ("Static", "Continue the import?", True, 0, True, 10, []),
            24: ("DirectUIHWND", "", True, 0, True, 10, []),
        }
        self.posted: list[tuple[int, int]] = []

    def EnumWindows(self, visit, extra) -> None:
        for hwnd in (1, 2, 3, 4, 5, 6, 7, 8):
            visit(hwnd, extra)

    def EnumChildWindows(self, hwnd, visit, extra) -> None:
        for child in self.windows[hwnd][6]:
            visit(child, extra)

    def GetClassName(self, hwnd):
        return self.windows[hwnd][0]

    def GetWindowText(self, hwnd):
        return self.windows[hwnd][1]

    def IsWindowVisible(self, hwnd):
        return self.windows[hwnd][2]

    def GetWindow(self, hwnd, kind):
        assert kind == 4
        return self.windows[hwnd][3]

    def IsWindowEnabled(self, hwnd):
        return self.windows[hwnd][4]

    def PostMessage(self, hwnd, message, wparam, lparam) -> None:
        self.posted.append((hwnd, message))


def _win32(gui: _Gui):
    def open_process(access, inherit, pid):
        if pid == 99:
            raise OSError("access denied")
        return pid

    paths = {10: r"C:\SW\SLDWORKS.exe", 20: r"C:\Other\app.exe"}
    process = SimpleNamespace(
        GetWindowThreadProcessId=lambda hwnd: (0, gui.windows[hwnd][5]),
        GetModuleFileNameEx=lambda handle, module: paths[handle],
    )
    return gui, process, SimpleNamespace(OpenProcess=open_process)


def test_closed_dialogs_belong_to_the_running_call() -> None:
    note_closed_dialog("outside a call")  # nobody to tell
    with collect_closed_dialogs() as outer:
        note_closed_dialog("one")
        with collect_closed_dialogs() as inner:
            note_closed_dialog("two")
        note_closed_dialog("three")
    note_closed_dialog("after")
    assert (outer, inner) == (["one", "three"], ["two"])


def test_only_modal_solidworks_dialogs_are_found() -> None:
    gui = _Gui()
    gui.windows[9] = ("#32770", "Locked", True, 1, True, 99, [])
    gui.EnumWindows = lambda visit, extra: [
        visit(h, extra) for h in (1, 2, 3, 5, 7, 8, 9)
    ]

    found = solidworks_dialogs(_win32(gui))
    assert [d.pid for d in found] == [10]

    assert [(d.hwnd, d.buttons, d.texts) for d in found] == [
        (2, ["Yes", "Cancel"], ["Continue the import?"])
    ]
    assert found[0].describe() == (
        "'SOLIDWORKS' (Continue the import?) (buttons: Yes, Cancel)"
    )
    assert Dialog(hwnd=1, title="").describe() == "'untitled'"


@pytest.mark.parametrize(
    ("kind", "buttons", "found"),
    [
        ("DirectUIHWND", ["&Yes", "&No"], True),  # the low memory warning
        ("DirectUIHWND", ["OK"], True),
        ("DirectUIHWND", ["Cancel"], False),  # a progress box
        ("DirectUIHWND", [], False),
        ("Static", ["OK", "Cancel"], False),  # an ordinary tool window
    ],
)
def test_a_task_dialog_that_asks_is_found_with_its_owner_enabled(
    kind, buttons, found
) -> None:
    gui = _Gui()
    children = [51, *range(52, 52 + len(buttons))]
    gui.windows[5] = ("#32770", "SOLIDWORKS", True, 6, True, 10, children)
    gui.windows[51] = (kind, "", True, 0, True, 10, [])
    for hwnd, caption in zip(children[1:], buttons, strict=True):
        gui.windows[hwnd] = ("Button", caption, True, 0, True, 10, [])

    assert [d.hwnd for d in solidworks_dialogs(_win32(gui))] == (
        [2, 5] if found else [2]
    )


def test_the_finder_imports_pywin32_and_is_empty_without_it(monkeypatch) -> None:
    gui, process, api = _win32(_Gui())
    for name, module in (
        ("win32gui", gui),
        ("win32process", process),
        ("win32api", api),
    ):
        monkeypatch.setitem(sys.modules, name, module)
    assert [d.hwnd for d in solidworks_dialogs()] == [2]
    monkeypatch.setitem(sys.modules, "win32gui", None)
    assert solidworks_dialogs() == []


def test_closing_tries_wm_close_then_a_cancel_button(monkeypatch) -> None:
    gui = _Gui()
    dialog = Dialog(hwnd=2, title="SOLIDWORKS")
    close_dialog(dialog, 0, gui)
    close_dialog(dialog, 1, gui)
    gui.windows[22] = ("Button", "&Apply", True, 0, True, 10, [])
    close_dialog(dialog, 1, gui)
    assert gui.posted == [(2, 0x0010), (22, 0x00F5), (2, 0x0010)]

    monkeypatch.setitem(sys.modules, "win32gui", gui)
    close_dialog(dialog, 0)
    assert gui.posted[-1] == (2, 0x0010)


def test_the_timeout_comes_from_the_environment(monkeypatch) -> None:
    monkeypatch.delenv("SOLIDWORKS_MCP_DIALOG_TIMEOUT_SECONDS", raising=False)
    assert timeout_seconds() == dialog_watch.DEFAULT_TIMEOUT_SECONDS
    monkeypatch.setenv("SOLIDWORKS_MCP_DIALOG_TIMEOUT_SECONDS", "-3")
    assert timeout_seconds() == 0.0
    monkeypatch.setenv("SOLIDWORKS_MCP_DIALOG_TIMEOUT_SECONDS", "soon")
    assert timeout_seconds() == dialog_watch.DEFAULT_TIMEOUT_SECONDS


def test_a_new_dialog_is_closed_after_the_timeout_and_retried() -> None:
    now = [0.0]
    up = [Dialog(hwnd=1, title="old")]
    tries: list[tuple[int, int]] = []

    def closer(dialog, attempt):
        tries.append((dialog.hwnd, attempt))
        if attempt == 2:
            raise OSError("gone")

    def finder():
        if now[0] == 99:
            raise OSError("scan failed")
        return list(up)

    watch = DialogWatch(10, retry=2, finder=finder, closer=closer, clock=lambda: now[0])
    watch._before = {1}
    up.append(Dialog(hwnd=2, title="Import", buttons=["OK", "Cancel"]))
    for t in (0, 5, 10, 11, 12, 15, 99):
        now[0] = t
        watch.check()

    assert tries == [(2, 0), (2, 1), (2, 2)]
    assert [(d.hwnd, s) for d, s in watch.closed] == [(2, 10)]
    assert watch.report("import_dxf") == (
        "SolidWorks opened a dialog during import_dxf and waited for an answer: "
        "'Import' (buttons: OK, Cancel). The server closed it after 10 s "
        "(as Cancel/No), so the step may be undone or half done."
    )
    assert DialogWatch(1).report("x") == ""


def test_the_watch_thread_closes_a_dialog_during_the_call() -> None:
    up: list[Dialog] = []
    closed: list[int] = []

    def closer(dialog, attempt):
        closed.append(dialog.hwnd)
        up.clear()

    with DialogWatch(0, poll=0.01, finder=lambda: list(up), closer=closer) as watch:
        up.append(Dialog(hwnd=5, title="Question"))
        deadline = time.monotonic() + 5
        while not closed and time.monotonic() < deadline:
            time.sleep(0.01)

    assert closed == [5]
    assert [d.hwnd for d, _ in watch.closed] == [5]
    assert not watch._thread.is_alive()


@pytest.mark.parametrize("hwnds", [[], [3]])
def test_exit_without_a_thread_is_harmless(hwnds) -> None:
    watch = DialogWatch(1, finder=lambda: [Dialog(hwnd=h, title="") for h in hwnds])
    watch.__exit__(None, None, None)
    assert watch.closed == []


def test_a_known_notice_is_acknowledged_at_once() -> None:
    """Simulation's OK-only "mesh is not current" notice does not wait the timeout."""
    now = [0.0]
    notice = Dialog(
        hwnd=7,
        title="Simulation",
        buttons=["OK"],
        texts=[
            "Mesh information is not current.\nMesh element size might have changed."
        ],
    )
    question = Dialog(
        hwnd=8, title="Simulation", buttons=["OK", "Cancel"], texts=notice.texts
    )
    assert notice.is_notice and not question.is_notice
    assert not Dialog(hwnd=9, title="x", buttons=["OK"], texts=["Saved."]).is_notice
    closed: list[int] = []
    watch = DialogWatch(
        15,
        finder=lambda: [notice, question],
        closer=lambda dialog, attempt: closed.append(dialog.hwnd),
        clock=lambda: now[0],
    )
    watch.check()
    now[0] = dialog_watch.NOTICE_SECONDS
    watch.check()

    assert closed == [7]
    assert watch.report("add_rib").startswith(
        "SolidWorks showed a notice during add_rib: 'Simulation' (Mesh information"
    )
    assert watch.report("add_rib").endswith(
        "The server acknowledged it; the step went ahead."
    )


def test_a_failed_solve_is_acknowledged_at_once_and_always_reported() -> None:
    """The box Simulation shows when a solve ended without results."""
    now = [0.0]
    box = Dialog(
        hwnd=7, title="Simulation", buttons=["OK"], texts=["bar-Static 1 : Failed"]
    )
    question = Dialog(
        hwnd=8, title="Simulation", buttons=["Yes", "No"], texts=box.texts
    )
    assert box.is_failed_solve and not box.is_notice
    assert not question.is_failed_solve
    closed: list[int] = []
    watch = DialogWatch(
        15,
        finder=lambda: [box, question],
        closer=lambda dialog, attempt: closed.append(dialog.hwnd),
        clock=lambda: now[0],
    )
    watch.check()
    now[0] = dialog_watch.NOTICE_SECONDS
    watch.check()

    assert closed == [7]
    assert watch.report("run_study") == (
        "SOLIDWORKS Simulation reported a failed solve during run_study: "
        "'Simulation' (bar-Static 1 : Failed) (buttons: OK). The server "
        "acknowledged it."
    )
