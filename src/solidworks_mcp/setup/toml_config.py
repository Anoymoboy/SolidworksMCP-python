"""Replace one ``[<section>.<name>]`` table in a TOML config, and nothing else.

Codex (its CLI, IDE extension and the ChatGPT desktop app) keeps its MCP
servers in ``~/.codex/config.toml``. The standard library reads TOML but
can't write it, so the entry is changed as text: the server's own table
(and its sub-tables, such as ``[mcp_servers.solidworks.env]``) is cut out and
a fresh one appended, which keeps every other line, comment included, as it
was. :mod:`.config_file` re-parses the result and checks that nothing but
the entry changed before anything is written.
"""

from __future__ import annotations

import json
import re
import tomllib
from typing import Any

# A table header: `[a.b]`, with optional spaces and a trailing comment.
_HEADER = re.compile(r"^\s*\[\s*([^\[\]]+?)\s*\]\s*(?:#.*)?$")
# One key of a dotted header: a quoted key or a bare one.
_KEY = re.compile(r'"(?:[^"\\]|\\.)*"|\'[^\']*\'|[^.\s]+')


def parse(text: str) -> dict[str, Any]:
    """Parse TOML text.

    Args:
        text: The file's text.

    Returns:
        The parsed document.

    Raises:
        tomllib.TOMLDecodeError: The text isn't valid TOML.
    """
    return tomllib.loads(text)


def replace_table(
    text: str, section: str, name: str, entry: dict[str, Any] | None
) -> str:
    """Cut ``[section.name]`` out of ``text`` and append ``entry`` in its place.

    Args:
        text: The file's current text.
        section: The table that holds the servers (``mcp_servers``).
        name: The server's key.
        entry: The new entry, or ``None`` to only remove the old one.

    Returns:
        The new text.
    """
    kept = _without_table(text, [section, name]).rstrip()
    if entry is None:
        return f"{kept}\n" if kept else ""
    block = _table(section, name, entry)
    return f"{kept}\n\n{block}" if kept else block


def _without_table(text: str, path: list[str]) -> str:
    """Drop the table at ``path`` and its sub-tables from ``text``.

    Args:
        text: TOML text.
        path: The table's key path, e.g. ``["mcp_servers", "solidworks"]``.

    Returns:
        The text without those tables' lines.
    """
    kept: list[str] = []
    skipping = False
    for line in text.splitlines(keepends=True):
        if line.lstrip().startswith("["):
            header = _HEADER.match(line)
            keys = _keys(header[1]) if header else []
            skipping = keys[: len(path)] == path
        if not skipping:
            kept.append(line)
    return "".join(kept)


def _keys(header: str) -> list[str]:
    """Split a table header into its keys, unquoting quoted ones.

    Args:
        header: The text between the brackets, e.g. ``mcp_servers."solidworks"``.

    Returns:
        The keys.
    """
    return [
        json.loads(key) if key.startswith('"') else key.strip("'")
        for key in _KEY.findall(header)
    ]


def _table(section: str, name: str, entry: dict[str, Any]) -> str:
    """Write ``entry`` as a TOML table.

    Args:
        section: The table that holds the servers.
        name: The server's key.
        entry: Its values: strings, integers, booleans and lists of them.

    Returns:
        The table, ending in a newline.
    """
    lines = [f"[{section}.{name}]"]
    lines += [f"{key} = {_value(value)}" for key, value in entry.items()]
    return "\n".join(lines) + "\n"


def _value(value: Any) -> str:
    """Write one TOML value.

    Strings become literal strings when they can (so a Windows path needs no
    escaping), else basic strings.

    Args:
        value: A string, integer, boolean, or list of those.

    Returns:
        The TOML text.

    Raises:
        TypeError: Any other type.
    """
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, str):
        if "'" in value or "\n" in value:
            return json.dumps(value, ensure_ascii=False)
        return f"'{value}'"
    if isinstance(value, list):
        return "[" + ", ".join(_value(item) for item in value) + "]"
    raise TypeError(f"Can't write a {type(value).__name__} to TOML.")
