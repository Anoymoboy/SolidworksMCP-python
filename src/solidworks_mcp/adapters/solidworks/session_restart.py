"""Restart SolidWorks and reopen the documents that were open.

A long session slows SolidWorks down and only a restart gives the memory
back. The restart is refused while any document has unsaved changes or has
never been saved, so nothing is lost: SolidWorks closes through
``ISldWorks.ExitApp``, the same program is started again, the adapter binds
to it on its own COM thread (``_ComSessionCoordinator.reattach``) and the
windows that were open are reopened, the active one last.
"""

from __future__ import annotations

import asyncio
import os
import subprocess
import threading
import time
from pathlib import PureWindowsPath
from typing import Any

from .. import sw_type_info as _sw_type_info
from ..base import AdapterResult, AdapterResultStatus
from .session_owner import SessionBusyError, busy_result

#: ``GetExitCodeProcess`` reports this while the process runs.
_STILL_ACTIVE = 259
#: PROCESS_QUERY_LIMITED_INFORMATION: enough to read the exit code.
_QUERY = 0x1000
_DOC_TYPES = {1: "Part", 2: "Assembly", 3: "Drawing"}
#: PROCESS_TERMINATE, to end a SolidWorks stuck after ExitApp.
_TERMINATE = 0x0001
#: Seconds SolidWorks gets to exit after ExitApp before it is ended.
#: Measured live: a copy that had run for two days closed its windows on
#: ExitApp and then spun one core for over 5 minutes without exiting.
CLOSE_GRACE_SECONDS = 60.0
#: Seconds to wait after SolidWorks reports its start-up done (add-ins load
#: and the task pane fills in its idle loop). Tests set it to 0.
_DEFAULT_SETTLE_SECONDS = 5.0


def process_alive(pid: int) -> bool:
    """Whether the process ``pid`` still runs."""
    import win32api
    import win32process

    try:
        handle = win32api.OpenProcess(_QUERY, False, pid)
    except Exception:
        return False
    try:
        return bool(win32process.GetExitCodeProcess(handle) == _STILL_ACTIVE)
    finally:
        handle.Close()


def running_pids() -> set[int]:
    """Every running SLDWORKS.exe.

    A second copy can run unseen (one started by a COM client while the
    first was still loading). Measured live: when the connected copy closed,
    the other one took the COM registration, so the restarted SolidWorks
    could never be reached. A restart is refused while another copy runs.
    """
    import win32api
    import win32process

    found = set()
    for pid in win32process.EnumProcesses():
        try:
            handle = win32api.OpenProcess(_QUERY, False, pid)
        except Exception:
            continue
        try:
            path = win32process.GetModuleFileNameEx(handle, 0)
        except Exception:
            continue
        finally:
            handle.Close()
        if PureWindowsPath(path).name.lower() == "sldworks.exe":
            found.add(int(pid))
    return found


def solidworks_running() -> bool:
    """Whether any SLDWORKS.exe runs (connect must then not start another)."""
    return bool(running_pids())


def terminate(pid: int) -> None:
    """End a SolidWorks process that did not exit after ExitApp."""
    import win32api

    handle = win32api.OpenProcess(_TERMINATE, False, pid)
    try:
        win32api.TerminateProcess(handle, 1)
    finally:
        handle.Close()


def executable(path: str) -> str:
    """The program to start: ``GetExecutablePath`` gives the install folder."""
    folder = PureWindowsPath(path)
    if folder.suffix.lower() == ".exe":
        return str(folder)
    return str(folder / "SLDWORKS.exe")


def launch(exe: str) -> None:
    """Start SolidWorks on its own, as a person would, not tied to this server."""
    flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(
        subprocess, "CREATE_NEW_PROCESS_GROUP", 0
    )
    subprocess.Popen(  # noqa: S603 - the path SolidWorks itself reported
        [exe],
        cwd=str(PureWindowsPath(exe).parent),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=flags,
        close_fds=True,
    )


def _headless() -> bool:
    """``SOLIDWORKS_MCP_HEADLESS`` keeps the window hidden (as connect does)."""
    return os.getenv("SOLIDWORKS_MCP_HEADLESS", "").strip().lower() in {
        "1",
        "true",
        "yes",
        "on",
    }


def settle_seconds() -> float:
    """The pause after start-up, from ``SOLIDWORKS_MCP_RESTART_SETTLE_SECONDS``."""
    try:
        return max(
            0.0,
            float(
                os.getenv(
                    "SOLIDWORKS_MCP_RESTART_SETTLE_SECONDS", _DEFAULT_SETTLE_SECONDS
                )
            ),
        )
    except ValueError:
        return _DEFAULT_SETTLE_SECONDS


def _refused(why: str) -> RuntimeError:
    return RuntimeError(
        f"Restart refused: {why}, so unsaved work could be missed. Check the open "
        "documents in the SolidWorks window, close any dialog there, then try again."
    )


def _read(obj: Any, member: str, kind: type, owner: str) -> Any:
    """``obj.member``, which must be a ``kind``: "nothing" is not "no".

    Raises:
        RuntimeError: SolidWorks did not say.
    """
    try:
        value = getattr(obj, member)
        value = value() if callable(value) else value
    except Exception as exc:
        raise _refused(f"{member} of {owner} could not be read ({exc})") from exc
    if not isinstance(value, kind):
        raise _refused(f"{member} of {owner} could not be read (got {value!r})")
    return value


def _same(one: Any, path: str, title: str, other: Any, row: dict[str, Any]) -> bool:
    """Whether the active document ``one`` is the listed ``other``."""
    mine, theirs = getattr(one, "_oleobj_", one), getattr(other, "_oleobj_", other)
    if mine is theirs or mine == theirs:
        return True
    if path or row["path"]:
        return bool(path.casefold() == row["path"].casefold())
    return bool(title == row["title"])


def inventory(app: Any) -> dict[str, Any]:
    """The process, its program and every open document (read on the COM thread).

    A restart ends the process, so a document this misses is lost with its
    changes. Every read must therefore answer, and the three things SolidWorks
    says about its documents (the list, the count, the active one) must agree.
    Parts loaded by an open assembly are in the list without a window; the
    count may include them or not.

    Raises:
        RuntimeError: Something could not be read, or does not agree.
    """
    from .io import _wrapped_documents

    active = _sw_type_info.flagged(app.ActiveDoc, "IModelDoc2")
    active_path = active_title = ""
    if active is not None:
        active_path = _read(active, "GetPathName", str, "the active document")
        active_title = _read(active, "GetTitle", str, "the active document")
    listed = app.GetDocuments()
    if isinstance(listed, (list, tuple)) and any(doc is None for doc in listed):
        raise _refused("a document in SolidWorks' list could not be read")
    documents = []
    found = False
    for number, doc in enumerate(_wrapped_documents(listed), 1):
        title = _read(doc, "GetTitle", str, f"open document {number}")
        path = _read(doc, "GetPathName", str, title)
        documents.append(
            {
                "title": title,
                "path": path,
                "type": _DOC_TYPES.get(_read(doc, "GetType", int, title), "Unknown"),
                "window": bool(_read(doc, "Visible", int, title)),
                "unsaved": bool(_read(doc, "GetSaveFlag", int, title)) or not path,
                "active": bool(path) and path.lower() == active_path.lower(),
            }
        )
        found = found or (
            active is not None
            and _same(active, active_path, active_title, doc, documents[-1])
        )
    if active is not None and not found:
        raise _refused(
            f"the active document {active_path or active_title} is not among the "
            f"{len(documents)} SolidWorks lists"
        )
    count = _read(app, "GetDocumentCount", int, "SolidWorks")
    windows = sum(d["window"] for d in documents)
    if not windows <= count <= len(documents):
        raise _refused(
            f"SolidWorks counts {count} open document(s) but lists {len(documents)}"
        )
    return {
        "pid": int(app.GetProcessID()),
        "exe": executable(str(app.GetExecutablePath())),
        "documents": documents,
    }


def reopen_order(documents: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Saved documents that had a window, the active one last.

    Parts loaded only by an open assembly have no window; opening the
    assembly loads them again.
    """
    shown = [d for d in documents if d["window"] and d["path"]]
    return sorted(shown, key=lambda d: d["active"])


class SolidWorksSessionRestartMixin:
    """``restart_solidworks`` for the pywin32 adapter."""

    swApp: Any
    currentModel: Any
    currentSketch: Any
    currentSketchManager: Any
    _attempt: Any
    _exclusive_session: Any
    _handle_com_operation: Any
    _known_session: Any
    _reattach_thread_id: int | None
    _reset_sketch_entity_registry: Any
    _session_coordinator: Any
    is_connected: Any
    open_model: Any

    def _restart_error(self, message: str, **data: Any) -> AdapterResult[Any]:
        return AdapterResult(
            status=AdapterResultStatus.ERROR, error=message, data=data or None
        )

    async def restart_solidworks(
        self, reopen: bool = True, timeout_seconds: float = 300.0
    ) -> AdapterResult[dict[str, Any]]:
        """See ``SolidWorksAdapter.restart_solidworks``."""
        if not self.is_connected():
            return self._restart_error("Not connected to SolidWorks")
        try:
            # Held from the first look until the process is gone: a document
            # another client opens in between would be lost unseen.
            with self._exclusive_session():
                closed = await self._close_solidworks(timeout_seconds)
        except SessionBusyError as exc:
            return busy_result("restart_solidworks", exc)
        if isinstance(closed, AdapterResult):
            return closed
        return await self._start_solidworks(
            *closed, reopen=reopen, timeout_seconds=timeout_seconds
        )

    async def _close_solidworks(
        self, timeout_seconds: float
    ) -> AdapterResult[Any] | tuple[dict[str, Any], bool, float]:
        """Close SolidWorks when nothing can be lost.

        Returns:
            What was open, whether the process had to be ended and when closing
            began; or the error.
        """
        before: AdapterResult[Any] = self._handle_com_operation(
            "restart_solidworks",
            lambda: inventory(_sw_type_info.flagged(self.swApp, "ISldWorks")),
        )
        if before.status == AdapterResultStatus.ERROR:
            return before
        state: dict[str, Any] = before.data or {}
        unsaved = [d for d in state["documents"] if d["unsaved"]]
        if unsaved:
            names = ", ".join(d["title"] for d in unsaved)
            return self._restart_error(
                f"Restart refused: {len(unsaved)} document(s) have unsaved "
                f"changes or were never saved: {names}. Save or close them first.",
                unsaved=unsaved,
            )
        exe, pid = state["exe"], state["pid"]
        if not os.path.isfile(exe):
            return self._restart_error(
                f"Restart refused: SolidWorks reported its program as {exe}, "
                "which does not exist."
            )

        others = sorted(running_pids() - {pid})
        if others:
            return self._restart_error(
                f"Restart refused: {len(others)} other SolidWorks process(es) "
                f"running ({', '.join(map(str, others))}). Close them first: "
                "after a restart the server could reach only the other copy.",
                other_instances=others,
            )
        start = time.monotonic()
        deadline = start + timeout_seconds
        # ExitApp ends the server mid-call, so its own reply is often a
        # disconnect error; the process exit below is the real check.
        app = self.swApp
        self._attempt(lambda: app.ExitApp())
        self.swApp = self._known_session = None  # both keep SolidWorks running
        self.currentModel = None
        self.currentSketch = None
        self.currentSketchManager = None
        self._reset_sketch_entity_registry()
        app = None

        # Nothing is unsaved (checked above), so a SolidWorks that closed its
        # windows but does not exit is ended after a grace period.
        forced = False
        grace = start + min(CLOSE_GRACE_SECONDS, timeout_seconds)
        while process_alive(pid):
            now = time.monotonic()
            if now > deadline:
                self._reattach_thread_id = threading.get_ident()
                return self._restart_error(
                    f"SolidWorks (process {pid}) did not close within "
                    f"{timeout_seconds:.0f} s, even when ended. "
                    "The server is disconnected until SolidWorks runs again.",
                    pid=pid,
                )
            if now > grace and not forced:
                self._attempt(lambda: terminate(pid))
                forced = True
            await asyncio.sleep(1.0)
        return state, forced, start

    async def _start_solidworks(
        self,
        state: dict[str, Any],
        forced: bool,
        start: float,
        *,
        reopen: bool,
        timeout_seconds: float,
    ) -> AdapterResult[dict[str, Any]]:
        """Start SolidWorks again and reopen what was open."""
        exe, pid = state["exe"], state["pid"]
        deadline = start + timeout_seconds
        # Another automation client may start SolidWorks the moment the old
        # one ends (seen live: a hidden copy appeared within a second). Use
        # that copy instead of starting a second one nobody could reach.
        await asyncio.sleep(2.0)
        started_elsewhere = sorted(running_pids())
        if not started_elsewhere:
            launch(exe)
        while not self._session_coordinator.reattach():
            if time.monotonic() > deadline:
                self._reattach_thread_id = threading.get_ident()
                return self._restart_error(
                    f"SolidWorks closed but did not start again within "
                    f"{timeout_seconds:.0f} s ({exe}). Start it by hand; the "
                    "next call reconnects.",
                    closed_pid=pid,
                )
            await asyncio.sleep(2.0)
        while not self._attempt(
            lambda: bool(self.swApp.StartupProcessCompleted), default=True
        ):
            if time.monotonic() > deadline:
                break
            await asyncio.sleep(1.0)
        if not _headless():
            self._attempt(lambda: setattr(self.swApp, "Visible", True))
        new_pid = self._attempt(lambda: int(self.swApp.GetProcessID()), default=None)
        pause = settle_seconds()
        if pause:
            await asyncio.sleep(pause)

        reopened: list[dict[str, Any]] = []
        failed: list[dict[str, Any]] = []
        targets = reopen_order(state["documents"]) if reopen else []
        for doc in targets:
            result = await self.open_model(doc["path"])
            entry = {"title": doc["title"], "path": doc["path"], "type": doc["type"]}
            if result.is_success:
                reopened.append(entry)
            else:
                failed.append({**entry, "error": result.error})
        last = targets[-1] if targets and targets[-1]["active"] else None
        active = (
            last["title"]
            if last and any(e["path"] == last["path"] for e in reopened)
            else None
        )
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={
                "restarted": True,
                "old_pid": pid,
                "new_pid": new_pid,
                "seconds": round(time.monotonic() - start, 1),
                "documents_before": len(state["documents"]),
                "forced_close": forced,
                "started_by_another_client": bool(started_elsewhere),
                "reopened": reopened,
                "failed": failed,
                "active_document": active,
            },
        )
