"""Write a file without losing the one it replaces, and prove it was written.

SolidWorks can stop to ask before it replaces a file, so an earlier file has
to be out of the way before an export. Deleting it lost the last good copy
whenever the write then failed. :func:`replacing` moves it aside in its own
folder instead, deletes it once the new file is there, and puts it back
otherwise. :func:`stamp` tells a file that was written from one that was
already there. No COM here.
"""

from __future__ import annotations

import os
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

from loguru import logger

#: ``swFileSaveError_e`` bits, from ``Save3`` / ``SaveAs3``.
_SAVE_ERRORS = {
    1: "general save error",
    2: "the file is read-only",
    4: "no file name",
    8: "the file name contains @",
    16: "the file is locked by another user or program",
    32: "that format is not available",
    256: "this document cannot be saved with that file extension",
    2048: "the path is too long",
    4096: "this document cannot be saved that way",
    8192: "its referenced files must be saved too",
}


def save_error(code: Any) -> str:
    """``"error 2: the file is read-only"`` for a save's error bits."""
    if isinstance(code, bool) or not isinstance(code, int) or not code:
        return f"returned {code!r}"
    names = [text for bit, text in _SAVE_ERRORS.items() if code & bit]
    return f"error {code}" + (f": {', '.join(names)}" if names else "")


def refuse_save_error(code: Any, path: str) -> None:
    """Raise when a save reported error bits, whatever it wrote.

    0, a bool and ``None`` say nothing either way (COM pitfall #70): for those
    the file decides.

    Raises:
        RuntimeError: ``code`` is an integer other than 0.
    """
    if isinstance(code, int) and not isinstance(code, bool) and code:
        raise RuntimeError(
            f"SolidWorks reported an error for {path} (SaveAs3 {save_error(code)}). "
            "What it wrote may be incomplete; an earlier file there was kept."
        )


def stamp(path: str | None) -> tuple[int, int] | None:
    """A file's size and modified time (ns), or ``None`` when there is no file."""
    if not path or not os.path.isfile(path):
        return None
    info = os.stat(path)
    return info.st_size, info.st_mtime_ns


def has_content(path: str) -> bool:
    """Whether ``path`` is a file with something in it."""
    return (stamp(path) or (0, 0))[0] > 0


def checked_extension(
    path: str, wanted: tuple[str, ...], label: str = "file_path"
) -> str:
    """``path``, when it ends in one of ``wanted`` (case ignored).

    Raises:
        ValueError: For any other extension, so a wrong path never replaces
            a file of another kind.
    """
    if os.path.splitext(path)[1].lower() not in wanted:
        raise ValueError(
            f"{label} must end in {' or '.join(wanted)} "
            f"(got {os.path.basename(path)!r}); nothing was written."
        )
    return path


def _require_content(path: str) -> None:
    if not os.path.isfile(path):
        raise RuntimeError(f"Nothing was written to {path}.")
    if not has_content(path):
        raise RuntimeError(f"The file written to {path} is empty.")


@contextmanager
def replacing(path: str) -> Iterator[bool]:
    """Move a file at ``path`` aside while the block writes a new one there.

    Yields:
        bool: Whether there was a file to replace. It is deleted when the
        block leaves a new file with something in it, and put back when the
        block does not or raises. Where there was none, whatever is at
        ``path`` after a failure stays: nothing proves who put it there.

    Raises:
        OSError: ``path`` is a folder, a read-only file, or in use.
        RuntimeError: The block wrote nothing or an empty file, or an earlier
            file could not be put back (the message says where it is).
    """
    if not os.path.exists(path):
        yield False
        _require_content(path)
        return
    if os.path.isdir(path):
        raise IsADirectoryError(f"{path} is a folder, not a file.")
    if not os.access(path, os.W_OK):
        raise PermissionError(
            f"{path} is read-only and was not replaced: give another path, or "
            "clear its read-only attribute."
        )
    aside = f"{path}.{uuid.uuid4().hex[:8]}.old"
    try:
        os.replace(path, aside)
    except OSError as exc:
        raise PermissionError(
            f"{path} is in use and was not replaced: close it in the program "
            f"that has it open, or give another path ({exc})."
        ) from exc
    try:
        yield True
        _require_content(path)
    except BaseException as exc:
        try:
            os.replace(aside, path)
        except OSError:
            raise RuntimeError(
                f"{exc} The earlier file could not be put back at {path}; it is "
                f"kept as {aside}."
            ) from exc
        raise
    try:
        os.remove(aside)
    except OSError as exc:
        logger.warning("The replaced file is still at {}: {}", aside, exc)
