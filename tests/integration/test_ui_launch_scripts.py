"""The scripts that start the UI server: dev-commands.ps1 and scripts/run-ui.ps1."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
RUN_UI = REPO / "scripts" / "run-ui.ps1"

windows = pytest.mark.skipif(
    sys.platform != "win32", reason="run-ui.ps1 manages Windows processes"
)

#: Defines run-ui.ps1's functions without running the script (which starts a server).
LOAD_FUNCTIONS = """
$ErrorActionPreference = "Stop"
$ast = [System.Management.Automation.Language.Parser]::ParseFile(
    $script, [ref]$null, [ref]$null)
$isFunction = {
    param($node)
    $node -is [System.Management.Automation.Language.FunctionDefinitionAst]
}
foreach ($function in $ast.FindAll($isFunction, $true)) {
    . ([scriptblock]::Create($function.Extent.Text))
}
"""

#: Stands in for uvicorn --reload: a parent that owns the port and a spawned worker
#: that shares its socket.
FAKE_UVICORN = """
import multiprocessing
import socket
import time

from uvicorn.worker import serve

if __name__ == "__main__":
    listener = socket.create_server(("127.0.0.1", 0))
    multiprocessing.get_context("spawn").Process(target=serve, args=(listener,)).start()
    print(listener.getsockname()[1], flush=True)
    time.sleep(120)
"""
FAKE_WORKER = """
import time


def serve(listener):
    time.sleep(120)
"""
LISTENER = """
import socket
import time

listener = socket.create_server(("127.0.0.1", 0))
print(listener.getsockname()[1], flush=True)
time.sleep(120)
"""


def _powershell(tmp_path: Path, body: str) -> subprocess.CompletedProcess[str]:
    """Run PowerShell code from a file, without a window."""
    file = tmp_path / "run.ps1"
    file.write_text(body, encoding="utf-8-sig")
    return _powershell_file(file)


def _powershell_file(file: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File"]
        + [str(file), *args],
        capture_output=True,
        text=True,
        errors="replace",
        timeout=120,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )


def _resolve_port(
    tmp_path: Path, venv_python: Path, port: int
) -> subprocess.CompletedProcess[str]:
    """Run run-ui.ps1's port check alone."""
    return _powershell(
        tmp_path,
        f"$script = '{RUN_UI}'\n{LOAD_FUNCTIONS}\n"
        f"$venvPython = '{venv_python}'\nResolve-UiPorts -Ports @({port})\n",
    )


@contextmanager
def _server(command: list[str]) -> Iterator[tuple[subprocess.Popen[str], int]]:
    """Start *command*, which prints the port it listens on, and always stop it."""
    process = subprocess.Popen(command, stdout=subprocess.PIPE, text=True)
    try:
        assert process.stdout is not None
        yield process, int(process.stdout.readline())
    finally:
        subprocess.run(
            ["taskkill", "/F", "/T", "/PID", str(process.pid)], capture_output=True
        )
        process.wait(timeout=30)
        process.stdout.close()


def _listening(port: int) -> bool:
    """Whether any process still holds the port."""
    out = subprocess.run(
        ["netstat", "-ano", "-p", "TCP"], capture_output=True, text=True, check=True
    ).stdout
    return re.search(rf"127\.0\.0\.1:{port}\s+0\.0\.0\.0:0", out) is not None


@pytest.fixture(scope="module")
def checkout(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """A folder laid out like this repository, with a small .venv of its own."""
    root = tmp_path_factory.mktemp("checkout")
    (root / "scripts").mkdir()
    shutil.copy(RUN_UI, root / "scripts")
    subprocess.run(
        [sys.executable, "-m", "venv", "--without-pip", str(root / ".venv")], check=True
    )
    site = root / ".venv" / "Lib" / "site-packages"
    for package, files in {
        "pip": {"__main__.py": "print('pip')"},
        "uvicorn": {"__main__.py": FAKE_UVICORN, "worker.py": FAKE_WORKER},
    }.items():
        (site / package).mkdir()
        (site / package / "__init__.py").touch()
        for name, code in files.items():
            (site / package / name).write_text(code, encoding="utf-8")
    return root


def test_dev_commands_names_scripts_that_exist() -> None:
    """dev-ui once named "scripts<CR>un-ui.ps1": an unescaped backslash-r."""
    raw = (REPO / "dev-commands.ps1").read_bytes()
    assert b"\r" not in raw.replace(b"\r\n", b"\n")

    names = re.findall(r'Join-Path \$PSScriptRoot "([^"]+\.ps1)"', raw.decode("utf-8"))

    assert r"scripts\run-ui.ps1" in names
    for name in names:
        assert (REPO / name.replace("\\", "/")).is_file(), name


@windows
def test_only_a_proven_ui_server_counts_as_ours(tmp_path: Path) -> None:
    venv = r"C:\repo\.venv\Scripts\python.exe"
    base = r"C:\Python313\python.exe"
    serve = "-m uvicorn solidworks_mcp.ui.server:app --host 127.0.0.1 --port 8766"
    cases: list[tuple[bool, str, str | None, str | None]] = [
        (True, "python", f'"{venv}" {serve} --reload', None),
        (True, "python", f'"{venv.upper()}" {serve}', None),
        (True, "python3.13", f'"{base}" {serve}', f'"{venv}" {serve}'),
        (True, "python", f'"{venv}" -m solidworks_mcp.ui.server', None),
        # Another program that happens to be Python, or whose details are hidden.
        (False, "python", f'"{base}" -m http.server 8766', None),
        (False, "python", None, None),
        (False, "<unknown>", None, None),
        (False, "pwsh", "pwsh -File other.ps1", None),
        # Names this repository or app without being its server.
        (False, "node", r"node C:\repo\tools\serve.js", None),
        (False, "powershell", rf"powershell C:\repo\scripts\run-ui.ps1 '{venv}'", None),
        (False, "python", f'"{venv}" -m http.server 8766', None),
        (False, "python", f'"{venv}" -m solidworks_mcp.server', None),
        (False, "python", f'"{venv}" -m uvicorn solidworks_mcp.ui.server:app2', None),
        # The same server from another checkout.
        (False, "python", rf'"D:\fork\.venv\Scripts\python.exe" {serve}', None),
    ]
    owners = [
        {"Name": name, "CommandLine": own, "ParentCommandLine": parent, "Path": base}
        for _, name, own, parent in cases
    ]
    (tmp_path / "owners.json").write_text(json.dumps(owners), encoding="utf-8")

    done = _powershell(
        tmp_path,
        f"$script = '{RUN_UI}'\n{LOAD_FUNCTIONS}\n"
        "$scriptDir = 'C:\\repo'\n"
        f"$venvPython = '{venv}'\n"
        f"$owners = Get-Content -Raw '{tmp_path / 'owners.json'}' | ConvertFrom-Json\n"
        "foreach ($owner in $owners) { [bool](Test-IsRepoUiProcess $owner) }\n",
    )

    assert done.returncode == 0, done.stderr
    answers = [line == "True" for line in done.stdout.split()]
    assert answers == [ours for ours, *_ in cases]


@windows
def test_an_unrelated_python_program_on_the_port_is_left_running(
    checkout: Path, tmp_path: Path
) -> None:
    venv_python = checkout / ".venv" / "Scripts" / "python.exe"
    with _server([sys.executable, "-c", LISTENER]) as (process, port):
        done = _resolve_port(tmp_path, venv_python, port)

        assert process.poll() is None
        assert _listening(port)
    assert done.returncode == 1
    assert f"Port {port} is already in use" in done.stderr


@windows
def test_a_stale_ui_server_is_stopped_with_its_reload_worker(
    checkout: Path, tmp_path: Path
) -> None:
    """The worker keeps the port open when only its parent is stopped."""
    venv_python = checkout / ".venv" / "Scripts" / "python.exe"
    command = [str(venv_python), "-m", "uvicorn", "solidworks_mcp.ui.server:app"]
    with _server([*command, "--reload"]) as (_process, port):
        assert _listening(port)

        done = _resolve_port(tmp_path, venv_python, port)

        assert done.returncode == 0, done.stderr
        assert done.stdout.count("Stopped stale UI process") == 2
        assert not _listening(port)


@windows
def test_a_dry_run_stops_nothing(checkout: Path) -> None:
    venv_python = checkout / ".venv" / "Scripts" / "python.exe"
    command = [str(venv_python), "-m", "uvicorn", "solidworks_mcp.ui.server:app"]
    with _server(command) as (process, port):
        done = _powershell_file(
            checkout / "scripts" / "run-ui.ps1", "-DryRun", "-BackendPort", str(port)
        )

        assert process.poll() is None
        assert _listening(port)
    assert done.returncode == 0, done.stderr
    assert "Dry run enabled" in done.stdout
    assert "Stopped" not in done.stdout
