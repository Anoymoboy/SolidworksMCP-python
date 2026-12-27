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
raised the dialog is affected; dialogs open before the call are left alone.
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


def solidworks_dialogs(win32: Any = None) -> list[Dialog]:
    """The modal dialogs SolidWorks shows now (empty off Windows).

    Args:
        win32: ``(win32gui, win32process, win32api)``; imported when None.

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

    def is_solidworks(pid: int) -> bool:
        if pid not in names:
            try:
                handle = api.OpenProcess(_PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
                path = process.GetModuleFileNameEx(handle, 0)
            except Exception:
                path = ""
            names[pid] = path.lower().endswith("sldworks.exe")
        return names[pid]

    found: list[Dialog] = []

    def visit(hwnd: int, _: Any) -> bool:
        if gui.GetClassName(hwnd) != "#32770" or not gui.IsWindowVisible(hwnd):
            return True
        owner = gui.GetWindow(hwnd, 4)  # GW_OWNER
        if not owner:
            return True
        pid = process.GetWindowThreadProcessId(hwnd)[1]
        if not is_solidworks(pid):
            return True
        dialog = Dialog(hwnd=hwnd, title=gui.GetWindowText(hwnd), pid=pid)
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

    Use it as a context manager around the call; ``closed`` then lists the
    dialogs it closed, with ``seconds`` they were up.
    """

    def __init__(
        self,
        timeout: float,
        *,
        poll: float = 0.25,
        retry: float = 2.0,
        finder: Callable[[], list[Dialog]] = solidworks_dialogs,
        closer: Callable[[Dialog, int], None] = close_dialog,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        """Set the timeout and the (replaceable) window helpers."""
        self.timeout = timeout
        self.poll = poll
        self.retry = retry
        self._finder = finder
        self._closer = closer
        self._clock = clock
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._before: set[int] = set()
        self._seen: dict[int, float] = {}
        self._tries: dict[int, tuple[int, float]] = {}
        self.closed: list[tuple[Dialog, float]] = []

    def __enter__(self) -> DialogWatch:
        """Note the dialogs already up and start watching."""
        self._before = {d.hwnd for d in self._safe_find()}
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

    def _safe_find(self) -> list[Dialog]:
        try:
            return self._finder()
        except Exception as exc:
            logger.debug("Dialog scan failed: {}", exc)
            return []

    def _run(self) -> None:
        while not self._stop.wait(self.poll):
            self.check()

    def check(self) -> None:
        """One scan: close each new dialog that has been up ``timeout`` seconds."""
        now = self._clock()
        for dialog in self._safe_find():
            if dialog.hwnd in self._before:
                continue
            first = self._seen.setdefault(dialog.hwnd, now)
            quick = dialog.is_notice or dialog.is_failed_solve
            wait = min(self.timeout, NOTICE_SECONDS) if quick else self.timeout
            if now - first < wait:
                continue
            attempt, last = self._tries.get(dialog.hwnd, (0, 0.0))
            if attempt and now - last < self.retry:
                continue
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
        """A sentence naming the dialogs closed during ``operation_name`` ('' if none)."""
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
