"""Close a SolidWorks dialog that a COM call opened and nobody will answer.

Some SolidWorks API calls stop on a modal dialog (an import options box, a
"continue?" question, a version notice) and do not return until a person
answers it. The server makes every COM call on its one event-loop thread, so
such a call froze the whole server: every later tool call waited behind it
(a DXF import hung 13 minutes this way).

:class:`DialogWatch` runs beside each COM call. A helper thread looks for a
modal dialog of the SolidWorks process (a visible ``#32770`` window whose
owner is disabled, or a task dialog that asks something) that appeared during
the call; once one has been up
``timeout`` seconds it closes it (``WM_CLOSE``, then a Cancel/No/Close/OK
click), which lets the call return. The thread touches only window handles,
never COM, so it keeps the threading rule of CLAUDE.md.

Other COM clients are still served while a dialog is up, so only the call that
raised the dialog is affected.

Only a dialog that is surely the call's is closed. Left for a person are those
of another SolidWorks, those from before the call (all of them when that list
could not be read), anything that may ask about saving, and every dialog once
someone used the keyboard or mouse in SolidWorks during the call (COM pitfall
#150). The call then waits, and its result says so.
"""

from __future__ import annotations

import os
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from typing import Any

from loguru import logger

from .session_owner import Process, still_runs

#: Seconds a dialog may stay up before the watch closes it.
DEFAULT_TIMEOUT_SECONDS = 15.0
_TIMEOUT_VARIABLE = "SOLIDWORKS_MCP_DIALOG_TIMEOUT_SECONDS"
#: Notices: OK-only messages that report something and ask nothing. They are
#: acknowledged after ``NOTICE_SECONDS`` instead of the full timeout. Simulation
#: shows the first on every rebuild of a part whose study has an older mesh.
NOTICES = ("mesh information is not current",)
NOTICE_SECONDS = 1.0
#: How Simulation's box about a solve without results ends ("bar-Static 1 :
#: Failed"). It has only an OK button too, so it is acknowledged as fast, but it
#: is always reported.
FAILED_SOLVE = " : failed"
#: Button captions tried, in order, when ``WM_CLOSE`` did not close a dialog.
_ANSWERS = ("cancel", "no", "close", "ok")
#: A key or click this long before the call may open a dialog within it.
_JUST_BEFORE_SECONDS = 2.0
_WM_CLOSE = 0x0010
_BM_CLICK = 0x00F5
_PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
#: Reports of the dialogs closed during the running tool call; None outside one.
_CLOSED_IN_CALL: ContextVar[list[str] | None] = ContextVar(
    "solidworks_dialogs_closed", default=None
)


@contextmanager
def collect_closed_dialogs() -> Iterator[list[str]]:
    """Gather what ``note_closed_dialog`` is told while the block runs."""
    notes: list[str] = []
    token = _CLOSED_IN_CALL.set(notes)
    try:
        yield notes
    finally:
        _CLOSED_IN_CALL.reset(token)


def note_closed_dialog(note: str) -> None:
    """Keep ``note`` for the reply of the tool call that is running, if any."""
    notes = _CLOSED_IN_CALL.get()
    if notes is not None:
        notes.append(note)


@dataclass
class Dialog:
    """A SolidWorks dialog: its window handle, title, buttons and texts."""

    hwnd: int
    title: str
    buttons: list[str] = field(default_factory=list)
    texts: list[str] = field(default_factory=list)
    pid: int | None = None

    @property
    def is_notice(self) -> bool:
        """Whether this is a known OK-only notice (see ``NOTICES``)."""
        text = " ".join(self.texts).lower()
        return [b.lower() for b in self.buttons] == ["ok"] and any(
            phrase in text for phrase in NOTICES
        )

    @property
    def is_failed_solve(self) -> bool:
        """Whether Simulation says here that a solve failed (OK is the only answer)."""
        return [b.lower() for b in self.buttons] == ["ok"] and any(
            text.lower().endswith(FAILED_SOLVE) for text in self.texts
        )

    @property
    def may_ask_to_save(self) -> bool:
        """Whether an answer here could throw work away.

        SolidWorks draws the text of some boxes itself, so it cannot be read.
        Three answers and no text is what "Save changes?" looks like then.
        """
        if [b.lower() for b in self.buttons] == ["ok"]:
            return False  # says something, asks nothing
        words = " ".join([self.title, *self.texts, *self.buttons]).lower()
        return "save" in words or (not self.texts and len(self.buttons) >= 3)

    def describe(self) -> str:
        """``'Title' ("text") (buttons: Yes, No)`` for an error message."""
        parts = [repr(self.title or "untitled")]
        if self.texts:
            parts.append("(" + " ".join(self.texts)[:200] + ")")
        if self.buttons:
            parts.append("(buttons: " + ", ".join(self.buttons) + ")")
        return " ".join(parts)


def timeout_seconds() -> float:
    """The dialog timeout from the environment; 0 turns the watch off."""
    try:
        return max(0.0, float(os.getenv(_TIMEOUT_VARIABLE, DEFAULT_TIMEOUT_SECONDS)))
    except ValueError:
        return DEFAULT_TIMEOUT_SECONDS


def _caption(text: str) -> str:
    """A button caption without its ``&`` accelerator."""
    return text.replace("&", "")


def user_input(win32: Any = None) -> tuple[int, float]:
    """The process in front (0 if none), and the seconds since any key or mouse use.

    Args:
        win32: ``(win32gui, win32process, win32api)``; imported when None.
    """
    if win32 is None:
        import win32api
        import win32gui
        import win32process

        win32 = (win32gui, win32process, win32api)
    gui, process, api = win32
    last = api.GetLastInputInfo()
    idle = ((api.GetTickCount() - last) % 2**32) / 1000
    front = gui.GetForegroundWindow()
    return (process.GetWindowThreadProcessId(front)[1] if front else 0), idle


def solidworks_dialogs(win32: Any = None, pid: int | None = None) -> list[Dialog]:
    """The modal dialogs SolidWorks shows now (empty off Windows).

    Args:
        win32: ``(win32gui, win32process, win32api)``; imported when None.
        pid: Look at this process only, which is known to be SolidWorks.
            Without it, at every ``SLDWORKS.exe`` that can be read.

    Returns:
        list[Dialog]: Visible ``#32770`` windows of ``SLDWORKS.exe`` whose
        owner window is disabled (the mark of a modal dialog), and task
        dialogs with an OK or a Yes and a No button. SolidWorks' warning about
        low memory is one of those, and leaves its owner enabled.
    """
    if win32 is None:
        try:
            import win32api
            import win32gui
            import win32process
        except ImportError:
            return []
        win32 = (win32gui, win32process, win32api)
    gui, process, api = win32
    names: dict[int, bool] = {}

    def is_solidworks(other: int) -> bool:
        if pid is not None:
            return other == pid
        if other not in names:
            try:
                handle = api.OpenProcess(
                    _PROCESS_QUERY_LIMITED_INFORMATION, False, other
                )
                path = process.GetModuleFileNameEx(handle, 0)
            except Exception:
                path = ""
            names[other] = path.lower().endswith("sldworks.exe")
        return names[other]

    found: list[Dialog] = []

    def visit(hwnd: int, _: Any) -> bool:
        if gui.GetClassName(hwnd) != "#32770" or not gui.IsWindowVisible(hwnd):
            return True
        owner = gui.GetWindow(hwnd, 4)  # GW_OWNER
        if not owner:
            return True
        window_pid = process.GetWindowThreadProcessId(hwnd)[1]
        if not is_solidworks(window_pid):
            return True
        dialog = Dialog(hwnd=hwnd, title=gui.GetWindowText(hwnd), pid=window_pid)
        kinds: set[str] = set()

        def child(sub: int, _: Any) -> bool:
            kind, text = gui.GetClassName(sub), gui.GetWindowText(sub).strip()
            kinds.add(kind)
            if text and kind == "Button":
                dialog.buttons.append(_caption(text))
            elif text and kind == "Static":
                dialog.texts.append(text)
            return True

        gui.EnumChildWindows(hwnd, child, None)
        answers = {b.lower() for b in dialog.buttons}
        asks = "DirectUIHWND" in kinds and ("ok" in answers or answers >= {"yes", "no"})
        if asks or not gui.IsWindowEnabled(owner):
            found.append(dialog)
        return True

    gui.EnumWindows(visit, None)
    return found


def close_dialog(dialog: Dialog, attempt: int, win32gui: Any = None) -> None:
    """Close ``dialog``: ``WM_CLOSE`` first, then click a Cancel/No/Close/OK button.

    Args:
        dialog: The dialog to close.
        attempt: 0 for the first try; later tries click a button.
        win32gui: The ``win32gui`` module; imported when None.
    """
    if win32gui is None:
        import win32gui
    if attempt == 0:
        win32gui.PostMessage(dialog.hwnd, _WM_CLOSE, 0, 0)
        return
    buttons: list[tuple[str, int]] = []

    def child(sub: int, _: Any) -> bool:
        if win32gui.GetClassName(sub) == "Button":
            buttons.append((_caption(win32gui.GetWindowText(sub)).lower(), sub))
        return True

    win32gui.EnumChildWindows(dialog.hwnd, child, None)
    for answer in _ANSWERS:
        for caption, hwnd in buttons:
            if caption == answer:
                win32gui.PostMessage(hwnd, _BM_CLICK, 0, 0)
                return
    win32gui.PostMessage(dialog.hwnd, _WM_CLOSE, 0, 0)


class DialogWatch:
    """Watch for, and close, dialogs that appear while a COM call runs.

    Use it as a context manager around the call, while this client has the
    SolidWorks process to itself (``session_owner.exclusive``). ``closed`` then
    lists the dialogs it closed, with ``seconds`` they were up, and ``left`` the
    ones a person had to answer, with the reason.
    """

    def __init__(
        self,
        timeout: float,
        owner: Process,
        *,
        poll: float = 0.25,
        retry: float = 2.0,
        finder: Callable[[], list[Dialog]] | None = None,
        closer: Callable[[Dialog, int], None] = close_dialog,
        person: Callable[[], tuple[int, float]] = user_input,
        alive: Callable[[Process], bool] = still_runs,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        """Set the timeout, the SolidWorks watched and the window helpers."""
        self.timeout = timeout
        self.owner = owner
        self.poll = poll
        self.retry = retry
        self._finder = finder or (lambda: solidworks_dialogs(pid=owner.pid))
        self._closer = closer
        self._person = person
        self._alive = alive
        self._clock = clock
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        #: Dialogs from before the call; None when they could not be listed.
        self._before: set[int] | None = None
        #: Why nothing may be closed during this call ('' when something may).
        self._hands_off = ""
        self._looked = clock() - _JUST_BEFORE_SECONDS
        self._seen: dict[int, float] = {}
        self._tries: dict[int, tuple[int, float]] = {}
        self.closed: list[tuple[Dialog, float]] = []
        self.left: dict[int, tuple[Dialog, str]] = {}

    def __enter__(self) -> DialogWatch:
        """Note the dialogs already up and start watching."""
        self._looked = self._clock() - _JUST_BEFORE_SECONDS
        up = self._safe_find()
        if up is None:  # a window that closed during the scan; the call waits
            up = self._safe_find()
        if up is not None:
            self._before = {d.hwnd for d in up}
        self._look_for_a_person(self._clock())
        self._thread = threading.Thread(
            target=self._run, name="solidworks-dialog-watch", daemon=True
        )
        self._thread.start()
        return self

    def __exit__(self, *_: Any) -> None:
        """Stop watching."""
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=2.0)

    def _safe_find(self) -> list[Dialog] | None:
        try:
            return self._finder()
        except Exception as exc:
            logger.debug("Dialog scan failed: {}", exc)
            return None

    def _look_for_a_person(self, now: float) -> None:
        """Keep hands off for good once someone works in SolidWorks itself.

        A dialog can then be theirs, and nothing tells it from the call's.
        """
        if self._hands_off:
            return
        try:
            front, idle = self._person()
        except Exception as exc:
            logger.debug("Reading the last key or mouse use failed: {}", exc)
            self._hands_off = "it is unknown whether someone is using SolidWorks"
            return
        if front == self.owner.pid and now - idle >= self._looked:
            self._hands_off = "someone was using SolidWorks, so it may be theirs"
        elif front:  # with no window in front, the next look covers this time too
            self._looked = now

    def _why_leave(self, dialog: Dialog) -> str:
        """Why ``dialog`` is a person's to answer ('' when the watch may close it)."""
        if self._before is None:
            return "the dialogs from before the call could not be listed"
        if dialog.may_ask_to_save:
            return "it may ask about saving"
        return self._hands_off

    def _run(self) -> None:
        while not self._stop.wait(self.poll):
            self.check()

    def check(self) -> None:
        """One scan: close the call's dialogs that were up ``timeout`` seconds."""
        now = self._clock()
        self._look_for_a_person(now)
        up = self._safe_find()
        if up is None:
            return
        # Windows reuses window handles: one that went and came back starts anew.
        for hwnd in self._seen.keys() - {d.hwnd for d in up}:
            del self._seen[hwnd]
            self._tries.pop(hwnd, None)
        for dialog in up:
            if dialog.pid != self.owner.pid or dialog.hwnd in (self._before or ()):
                continue
            first = self._seen.setdefault(dialog.hwnd, now)
            quick = dialog.is_notice or dialog.is_failed_solve
            wait = min(self.timeout, NOTICE_SECONDS) if quick else self.timeout
            if now - first < wait:
                continue
            if reason := self._why_leave(dialog):
                if now - first >= self.timeout and dialog.hwnd not in self.left:
                    self.left[dialog.hwnd] = (dialog, reason)
                    logger.warning(
                        "SolidWorks waits for a person to answer {}: {}",
                        dialog.describe(),
                        reason,
                    )
                continue
            attempt, last = self._tries.get(dialog.hwnd, (0, 0.0))
            if attempt and now - last < self.retry:
                continue
            if self._stop.is_set() or not self._alive(self.owner):
                return  # the call has returned, or its SolidWorks is gone
            if attempt == 0:
                self.closed.append((dialog, now - first))
                logger.warning(
                    "Closing SolidWorks dialog {} after {:.0f} s",
                    dialog.describe(),
                    now - first,
                )
            try:
                self._closer(dialog, attempt)
            except Exception as exc:
                logger.debug("Closing dialog {} failed: {}", dialog.hwnd, exc)
            self._tries[dialog.hwnd] = (attempt + 1, now)

    def report(self, operation_name: str) -> str:
        """What happened to dialogs during ``operation_name`` ('' if nothing)."""
        parts = (self._closed_report(operation_name), self._left_report())
        return " ".join(part for part in parts if part)

    def _left_report(self) -> str:
        """The dialogs a person had to answer ('' if none)."""
        if not self.left:
            return ""
        shown = "; ".join(f"{d.describe()}: {why}" for d, why in self.left.values())
        return (
            f"The call waited for a person to answer a SolidWorks dialog ({shown}). "
            "The server did not touch it. Check the model, since the answer decides "
            "what was done."
        )

    def _closed_report(self, operation_name: str) -> str:
        """The dialogs closed during ``operation_name`` ('' if none)."""
        if not self.closed:
            return ""
        shown = "; ".join(d.describe() for d, _ in self.closed)
        waited = max(seconds for _, seconds in self.closed)
        if all(d.is_notice for d, _ in self.closed):
            return (
                f"SolidWorks showed a notice during {operation_name}: {shown}. "
                "The server acknowledged it; the step went ahead."
            )
        if all(d.is_notice or d.is_failed_solve for d, _ in self.closed):
            return (
                f"SOLIDWORKS Simulation reported a failed solve during "
                f"{operation_name}: {shown}. The server acknowledged it."
            )
        return (
            f"SolidWorks opened a dialog during {operation_name} and waited for "
            f"an answer: {shown}. The server closed it after {waited:.0f} s "
            "(as Cancel/No), so the step may be undone or half done."
        )
