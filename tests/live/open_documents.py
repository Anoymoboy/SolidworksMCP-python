"""Close the documents the live tests opened, and no others.

``ISldWorks::CloseAllDocuments(True)`` also closes, without a question, a
document somebody is working in, and its unsaved changes are gone. The live
tests therefore note what is open before the first one runs and close only what
came after that.

A demo (``SW_DEMO_KEEP_OPEN``) leaves its documents on screen; they are written
to a small file so that the next demo, a process of its own, can close them.
"""

from __future__ import annotations

import json
import tempfile
from pathlib import Path
from typing import Any

#: Path (or title, when never saved) of each document to leave alone; None
#: until ``remember_open_documents`` ran.
_keep: set[str] | None = None
_LEFT_OPEN = Path(tempfile.gettempdir()) / "solidworks_mcp_demo_documents.json"


def _open_documents(adapter: Any) -> set[str]:
    """What is open now, by path, or by title when never saved."""
    raw = adapter._attempt(lambda: adapter.swApp.GetDocuments(), default=None)
    documents = raw if isinstance(raw, (list, tuple)) else [raw]
    names: set[str] = set()
    for document in documents:
        if document is None:
            continue
        for member in ("GetPathName", "GetTitle"):
            name = adapter._attempt(
                lambda d=document, m=member: adapter._get_attr_or_call(d, m),
                default=None,
            )
            if name:
                names.add(str(name))
                break
    return names


def remembered() -> bool:
    """Whether this run has noted what was open before it."""
    return _keep is not None


def remember_open_documents(adapter: Any, solidworks_pid: int | None) -> None:
    """Note, once per run, the documents that are not the tests' to close."""
    global _keep
    if _keep is not None:
        return
    _keep = _open_documents(adapter)
    try:
        left = json.loads(_LEFT_OPEN.read_text(encoding="utf-8"))
        if left["solidworks_pid"] == solidworks_pid:
            _keep -= set(left["documents"])
    except (OSError, ValueError, KeyError, TypeError):
        pass  # no demo left anything open


def note_demo_documents(adapter: Any, solidworks_pid: int | None) -> None:
    """Write down what a demo leaves open, for the next one to close."""
    documents = sorted(_open_documents(adapter) - (_keep or set()))
    _LEFT_OPEN.write_text(
        json.dumps({"solidworks_pid": solidworks_pid, "documents": documents}),
        encoding="utf-8",
    )


def close_test_documents(adapter: Any) -> None:
    """Close every document opened since ``remember_open_documents``."""
    if _keep is None:
        return
    for _ in range(3):  # a part shown in an assembly closes after it
        ours = _open_documents(adapter) - _keep
        if not ours:
            return
        for name in sorted(ours):
            adapter._attempt(lambda n=name: adapter.swApp.CloseDoc(n))
