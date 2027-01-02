"""Tests for the watch that closes unanswered SolidWorks dialogs."""

from __future__ import annotations

import sys
import time
from pathlib import Path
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
    user_input,
)
from solidworks_mcp.adapters.solidworks.session_owner import Process

_SW = Process(10, 100)
#: As SolidWorks 2025 showed it.
_MESH_NOTICE = (
    "Mesh information is not current.\n"
    "Mesh element size / tolerance, model, or geometry IDs might have changed "
    "since the last mesh definition."
)


def _notice(**changes) -> Dialog:
    """Simulation's mesh notice, which the watch knows."""
    values = {
        "hwnd": 2,
        "title": "Simulation",
        "buttons": ["OK"],
        "texts": [_MESH_NOTICE],
        "pid": 10,
    }
    return Dialog(**{**values, **changes})


def _watch(finder, closer, clock, **kwargs) -> DialogWatch:
    """A watch entered with no dialog up, checked by hand; nobody is at work."""
    options = {"person": lambda: (77, 0.0), "alive": lambda _p: True, **kwargs}
    watch = DialogWatch(15, _SW, finder=finder, closer=closer, clock=clock, **options)
    watch._before = set()
    return watch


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


def test_the_scan_can_be_kept_to_one_process() -> None:
    """Two SolidWorks run; the other one's dialogs are not even listed."""
    gui = _Gui()
    gui.windows[3] = ("#32770", "SOLIDWORKS", True, 4, True, 20, [])

    def forbidden(*_args):
        raise AssertionError("the process is known; its name is not read")

    win32 = (gui, _win32(gui)[1], SimpleNamespace(OpenProcess=forbidden))
    assert [d.hwnd for d in solidworks_dialogs(win32, pid=10)] == [2]
    assert [d.hwnd for d in solidworks_dialogs(win32, pid=20)] == [3]


@pytest.mark.parametrize(
    ("front", "last", "expected"),
    [(1, 9_000, (10, 1.0)), (0, 9_000, (0, 1.0)), (1, 2**32 - 5_000, (10, 15.0))],
    ids=["in SolidWorks", "no window in front", "the tick count wrapped"],
)
def test_who_used_the_computer_last(monkeypatch, front, last, expected) -> None:
    gui, process, _ = _win32(_Gui())
    gui.GetForegroundWindow = lambda: front
    api = SimpleNamespace(GetLastInputInfo=lambda: last, GetTickCount=lambda: 10_000)
    assert user_input((gui, process, api)) == expected

    for name, module in (
        ("win32gui", gui),
        ("win32process", process),
        ("win32api", api),
    ):
        monkeypatch.setitem(sys.modules, name, module)
    assert user_input() == expected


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


def _notice_window() -> _Gui:
    """Window 2 is Simulation's mesh notice: a text and an OK button."""
    gui = _Gui()
    gui.windows[2] = ("#32770", "Simulation", True, 1, True, 10, [22, 23])
    gui.windows[22] = ("Button", "&OK", True, 0, True, 10, [])
    gui.windows[23] = ("Static", _MESH_NOTICE, True, 0, True, 10, [])
    return gui


def test_closing_tries_wm_close_then_the_ok_button(monkeypatch) -> None:
    gui = _notice_window()
    win32 = _win32(gui)
    (dialog,) = solidworks_dialogs(win32, pid=10)
    assert dialog.is_notice
    close_dialog(dialog, 0, win32[:2])
    close_dialog(dialog, 1, win32[:2])
    assert gui.posted == [(2, 0x0010), (22, 0x00F5)]

    monkeypatch.setitem(sys.modules, "win32gui", gui)
    monkeypatch.setitem(sys.modules, "win32process", win32[1])
    close_dialog(dialog, 0)
    assert gui.posted[-1] == (2, 0x0010)


@pytest.mark.parametrize(
    ("hwnd", "now"),
    [
        (23, ("Static", "Overwrite existing file?", True, 0, True, 10, [])),
        (22, ("Button", "&Yes", True, 0, True, 10, [])),
        (23, ("DirectUIHWND", "", True, 0, True, 10, [])),
        (2, ("#32770", "Simulation", True, 1, True, 11, [22, 23])),
        (2, ("#32770", "SOLIDWORKS", True, 1, True, 10, [22, 23])),
        (2, ("#32770", "Simulation", False, 1, True, 10, [22, 23])),
        (2, ("Notepad", "Simulation", True, 1, True, 10, [22, 23])),
    ],
    ids=["text", "button", "drawn", "process", "title", "hidden", "class"],
)
@pytest.mark.parametrize("attempt", [0, 1])
def test_a_window_that_changed_since_the_scan_gets_nothing(attempt, hwnd, now) -> None:
    gui = _notice_window()
    win32 = _win32(gui)
    (dialog,) = solidworks_dialogs(win32, pid=10)
    gui.windows[hwnd] = now

    with pytest.raises(OSError, match="not that dialog any more"):
        close_dialog(dialog, attempt, win32[:2])
    assert gui.posted == []


def test_the_timeout_comes_from_the_environment(monkeypatch) -> None:
    monkeypatch.delenv("SOLIDWORKS_MCP_DIALOG_TIMEOUT_SECONDS", raising=False)
    assert timeout_seconds() == dialog_watch.DEFAULT_TIMEOUT_SECONDS
    monkeypatch.setenv("SOLIDWORKS_MCP_DIALOG_TIMEOUT_SECONDS", "-3")
    assert timeout_seconds() == 0.0
    monkeypatch.setenv("SOLIDWORKS_MCP_DIALOG_TIMEOUT_SECONDS", "soon")
    assert timeout_seconds() == dialog_watch.DEFAULT_TIMEOUT_SECONDS


def test_closing_a_notice_is_retried() -> None:
    now = [0.0]
    up = [Dialog(hwnd=1, title="old", pid=10)]
    tries: list[tuple[int, int]] = []

    def closer(dialog, attempt):
        tries.append((dialog.hwnd, attempt))
        if len(tries) in (1, 4):
            raise OSError("not now")

    def finder():
        if now[0] == 99:
            raise OSError("scan failed")
        return list(up)

    watch = _watch(finder, closer, lambda: now[0], retry=2)
    watch._before = {1}
    up.append(_notice())
    for t in (0, 1, 2, 3, 4, 5, 7, 99):
        now[0] = t
        watch.check()
        if t == 1:
            assert watch.closed == [], "nothing was sent, so nothing is reported"

    assert tries == [(2, 0), (2, 0), (2, 1), (2, 2)]
    assert [(d.hwnd, s) for d, s in watch.closed] == [(2, 3)]
    assert DialogWatch(1, _SW).report("x") == ""


def test_the_watch_thread_closes_a_dialog_during_the_call() -> None:
    up: list[Dialog] = []
    closed: list[int] = []

    def closer(dialog, attempt):
        closed.append(dialog.hwnd)
        up.clear()

    with DialogWatch(
        0,
        _SW,
        poll=0.01,
        finder=lambda: list(up),
        closer=closer,
        person=lambda: (77, 0.0),
        alive=lambda _process: True,
    ) as watch:
        up.append(_notice(hwnd=5))
        deadline = time.monotonic() + 5
        while not closed and time.monotonic() < deadline:
            time.sleep(0.01)

    assert closed == [5]
    assert [d.hwnd for d, _ in watch.closed] == [5]
    assert not watch._thread.is_alive()


@pytest.mark.parametrize("hwnds", [[], [3]])
def test_exit_without_a_thread_is_harmless(hwnds) -> None:
    watch = DialogWatch(
        1, _SW, finder=lambda: [Dialog(hwnd=h, title="") for h in hwnds]
    )
    watch.__exit__(None, None, None)
    assert watch.closed == []


def test_a_known_notice_is_acknowledged_at_once() -> None:
    """Simulation's OK-only "mesh is not current" notice does not wait the timeout."""
    now = [0.0]
    notice = Dialog(
        hwnd=7,
        title="Simulation",
        buttons=["OK"],
        texts=[_MESH_NOTICE],
        pid=10,
    )
    question = Dialog(
        hwnd=8,
        title="Simulation",
        buttons=["OK", "Cancel"],
        texts=notice.texts,
        pid=10,
    )
    assert notice.is_notice and not question.is_notice
    assert not Dialog(hwnd=9, title="x", buttons=["OK"], texts=["Saved."]).is_notice
    closed: list[int] = []
    watch = _watch(
        lambda: [notice, question],
        lambda dialog, attempt: closed.append(dialog.hwnd),
        lambda: now[0],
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
        hwnd=7,
        title="Simulation",
        buttons=["OK"],
        texts=["bar-Static 1 : Failed"],
        pid=10,
    )
    question = Dialog(
        hwnd=8, title="Simulation", buttons=["Yes", "No"], texts=box.texts, pid=10
    )
    assert box.is_failed_solve and not box.is_notice
    assert not question.is_failed_solve
    closed: list[int] = []
    watch = _watch(
        lambda: [box, question],
        lambda dialog, attempt: closed.append(dialog.hwnd),
        lambda: now[0],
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


# --- whose dialog is it -----------------------------------------------------


class _Desk:
    """One dialog that comes up during a call, with a person at the computer."""

    def __init__(self, dialog: Dialog, **kwargs) -> None:
        self.now = 100.0
        self.up: list[Dialog] = []
        self.dialog = dialog
        self.scans_fail = 0
        self.front, self.last_input = 77, 0.0
        self.closed: list[int] = []
        self.watch = DialogWatch(
            15,
            _SW,
            finder=self._find,
            closer=lambda d, _attempt: self.closed.append(d.hwnd),
            person=self._person,
            clock=lambda: self.now,
            **{"alive": lambda _process: True, **kwargs},
        )
        self.watch._run = lambda: None  # the checks are made by hand

    def _find(self) -> list[Dialog]:
        if self.scans_fail:
            self.scans_fail -= 1
            raise OSError("scan failed")
        return list(self.up)

    def _person(self) -> tuple[int, float]:
        if self.front < 0:
            raise OSError("no desktop")
        return self.front, self.now - self.last_input

    def use(self, pid: int) -> None:
        """A key press in the program ``pid``."""
        self.front, self.last_input = pid, self.now

    def wait(self, seconds: float) -> None:
        for _ in range(round(seconds)):
            self.now += 1
            self.watch.check()

    def run(self) -> list[int]:
        """The call: the dialog comes up after 2 s and stays."""
        with self.watch:
            self.wait(2)
            self.up.append(self.dialog)
            self.wait(20)
        return self.closed


def _question(**changes) -> Dialog:
    values = {"title": "SOLIDWORKS", "buttons": ["Yes", "No"], "pid": 10, **changes}
    return Dialog(hwnd=2, **values)


def test_a_known_message_is_still_acknowledged() -> None:
    """With nobody at SolidWorks; typing in another program does not matter."""
    desk = _Desk(_notice())
    desk.use(77)
    assert desk.run()[0] == 2
    assert desk.watch.left == {}


@pytest.mark.parametrize("pid", [11, None])
def test_a_dialog_of_another_solidworks_is_not_ours(pid) -> None:
    for dialog in (_question(pid=pid), _notice(pid=pid)):
        desk = _Desk(dialog)
        assert desk.run() == [] and desk.watch.report("add_hole") == ""


@pytest.mark.parametrize(
    "dialog",
    [
        _question(texts=["Save changes to bracket.SLDPRT?"]),
        _question(texts=["Overwrite existing file?"]),
        _question(texts=["Replace changes?"], buttons=["OK", "Cancel"]),
        _question(texts=["Änderungen speichern?"], buttons=["Yes", "No", "Cancel"]),
        _question(texts=["Datei ersetzen?"], buttons=["Ja", "Nein"]),
        _question(),
        _question(custom_drawn=True),
        _question(buttons=["OK"]),
        _question(buttons=["OK"], texts=["The file was written."]),
        _question(buttons=[]),
        _notice(buttons=["OK", "Cancel"]),
        _notice(buttons=["OK", "Do not show again"]),
        _notice(buttons=["Cancel"]),
        _notice(custom_drawn=True),
        _notice(texts=[_MESH_NOTICE, "Delete the results?"]),
        _notice(texts=["Delete bar-Static 1 : Failed", "Continue?"]),
        _notice(title="Backup"),
        _notice(title="SOLIDWORKS"),
        _notice(title="Simulation Backup"),
        _notice(texts=["Mesh information is not current. It will be deleted."]),
        _notice(texts=[_MESH_NOTICE, "The results will be deleted."]),
        _notice(texts=["Mesh information is not available"]),
        _notice(title="Backup", texts=["Backup : Failed"]),
        _notice(title="SOLIDWORKS", texts=["bar-Static 1 : Failed"]),
        _notice(title="", texts=["bar-Static 1 : Failed"]),
        _notice(texts=["Old results are deleted.", "bar-Static 1 : Failed"]),
        _notice(texts=["Old results are deleted.\nbar-Static 1 : Failed"]),
    ],
    ids=lambda dialog: dialog.describe(),
)
def test_a_dialog_the_server_does_not_know_is_left_alone(dialog) -> None:
    """Same process, new during the call, nobody at work: still not enough."""
    desk = _Desk(dialog)
    assert desk.run() == []
    desk.wait(600)
    assert desk.closed == []
    assert desk.watch.report("close_model") == (
        "The call waited for a person to answer a SolidWorks dialog "
        f"({dialog.describe()}: the server does not know it, so a person has to "
        "decide). The server did not touch it. Check the model, since the answer "
        "decides what was done."
    )


@pytest.mark.parametrize("title", ["Simulation", "Simulation Student Edition"])
@pytest.mark.parametrize("text", [_MESH_NOTICE, "bar-Static 1 : Failed"])
def test_simulations_own_messages_are_known(title, text) -> None:
    """The titles and texts recorded from SolidWorks."""
    assert _Desk(_notice(title=title, texts=[text])).run()[0] == 2


def test_live_tests_never_answer_a_dialog_or_suspend_a_program() -> None:
    """They cannot tell their own message box or solver from someone else's."""
    live = Path(__file__).parents[3] / "live"
    files = sorted(live.glob("test_*.py"))
    assert files
    for file in files:
        text = file.read_text(encoding="utf-8")
        for name in ("close_dialog", "NtSuspendProcess", "SuspendThread"):
            assert name not in text, f"{file.name} uses {name}"


def test_a_notice_that_turns_into_a_question_is_left_alone() -> None:
    """The same window, with other contents at the next scan."""
    desk = _Desk(_notice())
    with desk.watch:
        desk.up.append(desk.dialog)
        desk.wait(1)
        desk.up[:] = [_notice(texts=["Overwrite existing file?"])]
        desk.wait(30)
    assert desk.closed == [] and len(desk.watch.left) == 1


def test_nothing_is_closed_after_someone_used_solidworks() -> None:
    """The person's dialog and the call's are the same process to Windows."""
    desk = _Desk(_notice())
    with desk.watch:
        desk.wait(1)
        desk.use(10)
        desk.up.append(desk.dialog)
        desk.wait(1)
        desk.use(77)  # back to the chat; the dialog may still be theirs
        desk.wait(30)
    assert desk.closed == []
    assert "someone was using SolidWorks" in desk.watch.report("add_hole")


def test_a_click_just_before_the_call_counts_too() -> None:
    desk = _Desk(_notice())
    desk.use(10)
    desk.now += 1
    assert desk.run() == []

    desk = _Desk(_notice())
    desk.use(10)
    desk.now += 60
    assert desk.run()[0] == 2


def test_a_click_is_not_missed_while_windows_changes_the_front_window() -> None:
    desk = _Desk(_notice())
    with desk.watch:
        desk.wait(1)
        desk.use(0)  # no window is in front for a moment
        desk.wait(1)
        desk.front = 10
        desk.up.append(desk.dialog)
        desk.wait(20)
    assert desk.closed == []


def test_an_unknown_person_is_a_person() -> None:
    desk = _Desk(_notice())
    desk.front = -1
    assert desk.run() == []
    assert "unknown whether someone" in desk.watch.report("add_hole")


def test_nothing_is_closed_when_the_first_scan_failed() -> None:
    """Every dialog looked new then, also one a person had open."""
    desk = _Desk(_notice())
    desk.scans_fail = 2
    assert desk.run() == []
    assert "could not be listed" in desk.watch.report("add_hole")

    desk = _Desk(_notice())
    desk.scans_fail = 1  # the call has not begun, so it can look again
    assert desk.run()[0] == 2


@pytest.mark.parametrize("state", ["SolidWorks is gone", "the call returned"])
def test_nothing_is_closed_after_the_call(state) -> None:
    gone = state == "SolidWorks is gone"
    desk = _Desk(_notice(), alive=lambda process: process == _SW and not gone)
    with desk.watch:
        desk.up.append(desk.dialog)
        if not gone:
            desk.watch.__exit__()
        desk.wait(20)
    assert desk.closed == [] and desk.watch.closed == []


def test_a_reused_window_handle_starts_anew() -> None:
    desk = _Desk(_question())
    with desk.watch:
        desk.up.append(desk.dialog)
        desk.wait(10)
        desk.up.clear()
        desk.wait(1)
        desk.up.append(_question(title="Another"))
        desk.wait(10)
        assert desk.watch.left == {}
        desk.wait(6)
    assert [d.title for d, _ in desk.watch.left.values()] == ["Another"]


def test_the_watch_scans_its_own_solidworks(monkeypatch) -> None:
    asked: list[int] = []
    monkeypatch.setattr(
        dialog_watch, "solidworks_dialogs", lambda pid: asked.append(pid) or []
    )
    DialogWatch(15, _SW, person=lambda: (77, 0.0)).check()
    assert asked == [10]
