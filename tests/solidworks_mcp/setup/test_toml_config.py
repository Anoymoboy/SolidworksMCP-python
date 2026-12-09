"""Tests for replacing one table in a TOML config as text."""

from __future__ import annotations

import tomllib

import pytest

from solidworks_mcp.setup.toml_config import parse, replace_table

ENTRY = {
    "command": r"C:\venv\Scripts\solidworks-mcp.exe",
    "args": ["--year", "2026"],
    "startup_timeout_sec": 60,
    "tool_timeout_sec": 1800,
}

CONFIG = """\
# my settings
model = "gpt-5"

[mcp_servers.todo]
command = "todo.exe"

[mcp_servers.todo.env]
TOKEN = "secret"

[mcp_servers.solidworks]
command = 'old.exe'
args = []

[mcp_servers.solidworks.env]
OLD = "1"

[profiles.fast]
model = "mini"
"""


def test_the_table_and_its_sub_tables_are_replaced_and_the_rest_kept() -> None:
    new = replace_table(CONFIG, "mcp_servers", "solidworks", ENTRY)

    data = parse(new)
    assert data["mcp_servers"]["solidworks"] == ENTRY
    assert data["mcp_servers"]["todo"] == {
        "command": "todo.exe",
        "env": {"TOKEN": "secret"},
    }
    assert data["profiles"] == {"fast": {"model": "mini"}}
    assert new.startswith("# my settings\n")
    assert "old.exe" not in new and "OLD" not in new
    assert new.endswith(
        "[mcp_servers.solidworks]\n"
        "command = 'C:\\venv\\Scripts\\solidworks-mcp.exe'\n"
        "args = ['--year', '2026']\n"
        "startup_timeout_sec = 60\n"
        "tool_timeout_sec = 1800\n"
    )


def test_remove_drops_only_the_table() -> None:
    new = replace_table(CONFIG, "mcp_servers", "solidworks", None)

    data = parse(new)
    assert "solidworks" not in data["mcp_servers"]
    assert data["profiles"]["fast"]["model"] == "mini"
    assert new.endswith("\n")


def test_an_empty_file_gets_just_the_table() -> None:
    assert replace_table("", "mcp_servers", "solidworks", {"command": "x"}) == (
        "[mcp_servers.solidworks]\ncommand = 'x'\n"
    )
    assert replace_table("", "mcp_servers", "solidworks", None) == ""


def test_quoted_headers_and_comments_are_recognised() -> None:
    text = (
        'a = 1\n[ mcp_servers."solidworks" ]  # ours\ncommand = "old"\n'
        "[mcp_servers.'solidworks'.env]\nX = '1'\n[mcp_servers.solidworks2]\ncommand = 'k'\n"
    )

    data = parse(replace_table(text, "mcp_servers", "solidworks", None))

    assert data == {"a": 1, "mcp_servers": {"solidworks2": {"command": "k"}}}


def test_arrays_of_tables_end_the_skipped_table() -> None:
    text = "[mcp_servers.solidworks]\ncommand = 'old'\n[[hooks]]\nrun = 'x'\n"

    data = parse(replace_table(text, "mcp_servers", "solidworks", None))

    assert data == {"hooks": [{"run": "x"}]}


@pytest.mark.parametrize(
    ("value", "toml"),
    [
        (True, "true"),
        (False, "false"),
        (7, "7"),
        ("it's", '"it\'s"'),
        ("two\nlines", '"two\\nlines"'),
        (["a", 1], "['a', 1]"),
    ],
)
def test_values_round_trip(value: object, toml: str) -> None:
    text = replace_table("", "s", "n", {"v": value})

    assert f"v = {toml}\n" in text
    assert tomllib.loads(text)["s"]["n"]["v"] == value


def test_other_types_are_refused() -> None:
    with pytest.raises(TypeError, match="dict"):
        replace_table("", "s", "n", {"v": {"nested": 1}})
