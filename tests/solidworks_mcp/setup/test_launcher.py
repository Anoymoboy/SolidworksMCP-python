"""Tests for the launcher command written into client configs."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

from solidworks_mcp.setup.launcher import in_uv_cache, server_command


@pytest.mark.parametrize("name", ["solidworks-mcp.exe", "solidworks-mcp"])
def test_the_console_script_beside_python(tmp_path: Path, name: str) -> None:
    (tmp_path / name).write_text("")
    python = str(tmp_path / "python.exe")

    assert server_command(python=python) == (str(tmp_path / name), [])
    assert server_command(mock=True, python=python) == (
        str(tmp_path / name),
        ["--mock"],
    )


def test_falls_back_to_the_module(tmp_path: Path) -> None:
    python = str(tmp_path / "python.exe")

    assert server_command(mock=True, python=python) == (
        python,
        ["-m", "solidworks_mcp.server", "--mock"],
    )


def test_defaults_to_this_python() -> None:
    command, _ = server_command()

    assert command.startswith(str(Path(sys.executable).parent))


@pytest.mark.parametrize(
    ("relative", "expected"),
    [
        ("uv/cache/archive-v0/AbC123/Scripts/python.exe", True),
        ("UV/Cache/Archive-V12/x/Scripts/python.exe", True),
        ("uv/tools/solidworks-mcp-python/Scripts/python.exe", False),
        ("project/.venv/Scripts/python.exe", False),
        ("archive-v0/x/Scripts/python.exe", False),  # no cache folder above it
    ],
)
def test_in_uv_cache(tmp_path: Path, relative: str, expected: bool) -> None:
    assert in_uv_cache(str(tmp_path / relative)) is expected


def test_a_real_entry_carries_its_year_and_a_mock_one_does_not(tmp_path: Path) -> None:
    python = str(tmp_path / "python.exe")

    assert server_command(year=2026, python=python) == (
        python,
        ["-m", "solidworks_mcp.server", "--year", "2026"],
    )
    assert server_command(mock=True, year=2026, python=python) == (
        python,
        ["-m", "solidworks_mcp.server", "--mock"],
    )
