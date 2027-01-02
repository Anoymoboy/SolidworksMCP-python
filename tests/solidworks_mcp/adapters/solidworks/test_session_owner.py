"""One client at a time in a SolidWorks process, and whose process is whose."""

from __future__ import annotations

import os
import subprocess
import sys
import threading
import uuid
from types import SimpleNamespace
from typing import Any

import pytest

from solidworks_mcp.adapters.solidworks import session_owner
from solidworks_mcp.adapters.solidworks.session_owner import (
    SESSION_BUSY,
    Process,
    SessionBusyError,
    busy_result,
    exclusive,
    identify,
    process_times,
    process_tree,
    started_at,
    started_by,
    still_runs,
)

windows_only = pytest.mark.skipif(
    sys.platform != "win32", reason="uses real Windows mutexes and processes"
)
_SW = Process(10, 100)


# --- which process ----------------------------------------------------------


class _Kernel32:
    """Times of a process started at 77 that used 0.5 s + 2 s."""

    def __init__(self, works: bool = True) -> None:
        self.works = works

    def GetProcessTimes(self, _handle: Any, *times: Any) -> bool:
        for slot, value in zip(times, (77, 0, 5_000_000, 20_000_000), strict=True):
            slot._obj.value = value
        return self.works


@pytest.fixture
def kernel32(monkeypatch: pytest.MonkeyPatch) -> _Kernel32:
    fake = _Kernel32()
    monkeypatch.setattr(
        session_owner.ctypes, "windll", SimpleNamespace(kernel32=fake), raising=False
    )

    def open_process(_access: int, _inherit: bool, pid: int) -> int:
        if pid == 3:
            raise OSError("access denied")
        return pid

    monkeypatch.setitem(
        sys.modules, "win32api", SimpleNamespace(OpenProcess=open_process)
    )
    return fake


def test_a_process_is_its_id_and_start_time(kernel32: _Kernel32) -> None:
    assert process_times(5) == (77, 2.5)
    assert identify(5) == Process(5, 77)
    assert still_runs(Process(5, 77))
    assert not still_runs(Process(5, 76)), "another process has the id now"


def test_what_cannot_be_read_is_nobodys_process(kernel32: _Kernel32) -> None:
    assert started_at(3) == 0
    assert not still_runs(Process(3, 77))
    for unknown in (3, None, 0, -1, "5"):
        with pytest.raises(SessionBusyError, match="which SolidWorks process"):
            identify(unknown)

    kernel32.works = False
    with pytest.raises(OSError, match="GetProcessTimes"):
        process_times(5)
    with pytest.raises(SessionBusyError):
        identify(5)


@pytest.mark.parametrize(
    ("tree", "born", "ours"),
    [
        ({7: 10}, {7: 200, 10: 100}, True),
        ({7: 8, 8: 10}, {7: 300, 8: 200, 10: 100}, True),
        ({7: 11}, {7: 200, 11: 90}, False),
        ({7: 10}, {7: 200, 10: 101}, False),
        ({7: 10}, {7: 200, 10: 250}, False),
        ({7: 8, 8: 10}, {7: 300, 10: 100}, False),
        ({7: 10}, {10: 100}, False),
        ({}, {7: 200, 10: 100}, False),
        ({7: 7}, {7: 200}, False),
        ({7: 8, 8: 7}, {7: 200, 8: 200}, False),
    ],
    ids=[
        "child",
        "grandchild",
        "child of another SolidWorks",
        "the id of SolidWorks belongs to another process",
        "parent id reused after the start",
        "the program between is gone",
        "the solver cannot be read",
        "not in the list",
        "its own parent",
        "a circle",
    ],
)
def test_only_a_proven_child_is_ours(tree: Any, born: Any, ours: bool) -> None:
    if len(tree) == 2 and tree[8] == 7:
        # equal start times could walk a circle for ever
        born = {7: 200, 8: 199}
    found = started_by(
        7,
        _SW,
        {pid: (parent, "x.exe") for pid, parent in tree.items()},
        lambda pid: born.get(pid, 0),
    )
    assert found is ours


@windows_only
def test_the_real_process_list_has_this_process() -> None:
    tree = process_tree()
    parent, name = tree[os.getpid()]
    assert parent == os.getppid() and name.lower().startswith("python")
    me = identify(os.getpid())
    assert still_runs(me) and not started_by(me.pid, me, tree)


def test_an_empty_process_list_is_an_error(monkeypatch: pytest.MonkeyPatch) -> None:
    def snapshot(*_args: Any) -> int:
        return 1

    kernel = SimpleNamespace(
        CreateToolhelp32Snapshot=snapshot,
        Process32FirstW=lambda *_: 0,
        CloseHandle=lambda *_: 1,
    )
    monkeypatch.setattr(
        session_owner.ctypes, "windll", SimpleNamespace(kernel32=kernel), raising=False
    )
    with pytest.raises(OSError, match="did not list"):
        process_tree()


# --- one client at a time: a simulated Windows ------------------------------


class _Mutexes:
    """The mutexes of one computer, as seen by one of its clients."""

    def __init__(self, shared: dict[str, Any], client: str) -> None:
        self.shared = shared
        self.client = client
        self.waits: list[int] = []
        self.open = 0

    def CreateMutex(self, _security: None, owned: bool, name: str) -> Any:
        assert not owned
        self.open += 1

        def close() -> None:
            self.open -= 1

        return SimpleNamespace(name=name, Close=close)

    def WaitForSingleObject(self, mutex: Any, milliseconds: int) -> int:
        self.waits.append(milliseconds)
        holder, depth, died = self.shared.get(mutex.name, (None, 0, False))
        if holder not in (None, self.client) and not died:
            return 0x102
        self.shared[mutex.name] = (self.client, 1 if died else depth + 1, False)
        return 0x80 if died else 0

    def ReleaseMutex(self, mutex: Any) -> None:
        holder, depth, _ = self.shared[mutex.name]
        assert holder == self.client
        self.shared[mutex.name] = (holder if depth > 1 else None, depth - 1, False)


@pytest.fixture
def clients() -> tuple[_Mutexes, _Mutexes]:
    shared: dict[str, Any] = {}
    return _Mutexes(shared, "claude"), _Mutexes(shared, "codex")


def test_a_second_client_is_refused_until_the_first_is_done(clients) -> None:
    claude, codex = clients
    with exclusive(_SW, event=claude):
        with (
            pytest.raises(SessionBusyError, match=r"process 10.*Nothing was done"),
            exclusive(_SW, 2, event=codex),
        ):
            pass
        with exclusive(Process(11, 100), event=codex):
            pass  # another SolidWorks is not affected
        with exclusive(Process(10, 101), event=codex):
            pass  # nor is a later one with the same id
    with exclusive(_SW, event=codex):
        pass
    assert claude.waits == [30_000] and codex.waits[0] == 2_000
    assert claude.open == codex.open == 0


def test_an_error_inside_releases_the_session(clients) -> None:
    claude, codex = clients
    for error in (ValueError, KeyboardInterrupt):
        with pytest.raises(error), exclusive(_SW, event=claude):
            raise error
        with exclusive(_SW, event=codex):
            pass


def test_the_same_client_may_enter_again(clients) -> None:
    claude, codex = clients
    with exclusive(_SW, event=claude):
        with exclusive(_SW, event=claude):
            pass
        with pytest.raises(SessionBusyError), exclusive(_SW, 0, event=codex):
            pass


def test_the_session_of_a_client_that_died_is_taken_over(clients) -> None:
    claude, codex = clients
    name = f"Global\\SolidWorksMCP-{_SW.pid}-{_SW.created}"
    claude.shared[name] = ("claude", 1, True)
    with exclusive(_SW, event=codex):
        assert claude.shared[name][0] == "codex"
    assert claude.shared[name][0] is None


def test_a_refused_lock_counts_as_busy() -> None:
    def refuse(*_args: Any) -> None:
        raise OSError("access denied")

    with (
        pytest.raises(SessionBusyError, match="access denied"),
        exclusive(_SW, event=SimpleNamespace(CreateMutex=refuse)),
    ):
        pass


def test_a_refusal_is_marked_for_the_breaker() -> None:
    result = busy_result("add_hole", SessionBusyError("taken."))
    assert result.is_error and result.metadata == {SESSION_BUSY: True}
    assert result.error == (
        "Error in add_hole: SolidWorks session busy: taken. Nothing was done."
    )


# --- one client at a time: real Windows mutexes -----------------------------

_OTHER_CLIENT = """
import os, sys
from solidworks_mcp.adapters.solidworks.session_owner import Process, exclusive
with exclusive(Process(int(sys.argv[1]), int(sys.argv[2])), 5):
    print("in", flush=True)
    sys.stdin.readline()
    if sys.argv[3] == "dies":
        os._exit(1)
"""


def _session() -> Process:
    """A process that cannot exist, so no running server shares its mutex."""
    return Process(uuid.uuid4().int % 2**32 + 2**32, uuid.uuid4().int % 2**60)


@windows_only
@pytest.mark.parametrize("ending", ["finishes", "dies"])
def test_another_process_keeps_the_session_until_it_ends(ending: str) -> None:
    session = _session()
    other = subprocess.Popen(
        [
            sys.executable,
            "-c",
            _OTHER_CLIENT,
            str(session.pid),
            str(session.created),
            ending,
        ],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
    )
    assert other.stdin and other.stdout
    assert other.stdout.readline().strip() == "in"
    with pytest.raises(SessionBusyError), exclusive(session, 0.1):
        pass
    other.communicate("go on\n", timeout=30)
    assert other.returncode == (1 if ending == "dies" else 0)
    with exclusive(session, 5):
        pass


@windows_only
def test_another_thread_is_another_client() -> None:
    session = _session()
    seen: list[str] = []

    def other() -> None:
        try:
            with exclusive(session, 0):
                seen.append("in")
        except SessionBusyError:
            seen.append("busy")

    def run() -> None:
        thread = threading.Thread(target=other)
        thread.start()
        thread.join(10)

    with exclusive(session), exclusive(session):
        run()
    run()
    assert seen == ["busy", "in"]
