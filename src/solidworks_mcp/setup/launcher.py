"""The command a client config runs to start this server.

It is always an absolute path, so the config works no matter where the
client starts it or what its PATH is: the launcher in the environment setup
itself runs from. Setup refuses to run from a temporary environment in uv's
cache (see :func:`in_uv_cache`), because that folder disappears when uv
cleans it.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

# uvx runs a tool from `<uv cache>/archive-v<n>/<hash>/`.
_UV_ARCHIVE = re.compile(r"archive-v\d+", re.IGNORECASE)


def in_uv_cache(python: str) -> bool:
    """Whether an interpreter lives in a temporary environment in uv's cache.

    ``uv tool install`` environments (under ``uv\\tools``) and project
    ``.venv`` folders are persistent and don't count.

    Args:
        python: The interpreter's path.

    Returns:
        True when a ``cache`` folder holds an ``archive-v<n>`` folder on the
        path to it.
    """
    parts = [part.lower() for part in Path(python).parts]
    return any(
        _UV_ARCHIVE.fullmatch(part) and "cache" in parts[:index]
        for index, part in enumerate(parts)
    )


def server_command(
    mock: bool = False,
    year: int | None = None,
    python: str | None = None,
) -> tuple[str, list[str]]:
    """The command and arguments that start this server.

    Args:
        mock: Add ``--mock``, so the server answers without SolidWorks.
        year: Add ``--year <year>``, the SolidWorks release the server works
            with; ignored with ``mock``.
        python: The interpreter to look beside; defaults to ``sys.executable``.

    Returns:
        ``(command, args)``: the ``solidworks-mcp`` console script in the
        environment's scripts folder or, without one, this Python running the
        server module.
    """
    python = python or sys.executable
    if mock:
        flags = ["--mock"]
    else:
        flags = ["--year", str(year)] if year else []
    scripts = Path(python).parent
    # `.exe` on Windows; the bare name elsewhere.
    for name in ("solidworks-mcp.exe", "solidworks-mcp"):
        launcher = scripts / name
        if launcher.is_file():
            return str(launcher), flags
    return python, ["-m", "solidworks_mcp.server", *flags]
