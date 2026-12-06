"""List and repoint the files a document references (add-reference-repair).

Measured live on SOLIDWORKS 2025 (``spikes/references/probe_references.py``;
``com-api-pitfalls.md`` #77):

* ``ISldWorks.GetDocumentDependencies2(path, traverse, search, read_only)``
  reads a document on disk, open or not, as a flat tuple ``(name, path,
  name, path, ...)``. It reports the stored path even when that file is
  gone, so a missing file is found by checking the disk.
* ``ISldWorks.ReplaceReferencedDocument(document, old, new)`` rewrites the
  reference in a document that is closed: True when done; False when
  ``old`` is not referenced or the document is open. Opened afterwards,
  the assembly loads the new file.
"""

from __future__ import annotations

import ntpath
import os
from typing import Any

#: The file types a reference can be swapped between.
_KINDS = {".sldprt": "part", ".sldasm": "assembly", ".slddrw": "drawing"}

# ---- pure helpers ------------------------------------------------------------------


def checked_path(value: Any, label: str = "document_path") -> str:
    """An absolute SOLIDWORKS document path.

    Raises:
        ValueError: Unless a path to a .sldprt, .sldasm or .slddrw file.
    """
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{label} must be the full path of a SOLIDWORKS file.")
    path = os.path.normpath(value.strip().strip('"'))
    if not (os.path.isabs(path) or ntpath.isabs(path)):
        raise ValueError(
            f"{label} must be an absolute path, e.g. C:\\work\\bracket.SLDASM."
        )
    if os.path.splitext(path)[1].casefold() not in _KINDS:
        raise ValueError(f"{label} must be a .sldprt, .sldasm or .slddrw file.")
    return path


def pairs(raw: Any) -> list[tuple[str, str]]:
    """``(name, path)`` pairs from the flat tuple SOLIDWORKS returns."""
    items = [str(v) for v in list(raw or [])]
    return [(items[i], items[i + 1]) for i in range(0, len(items) - 1, 2)]


def describe(raw: Any, exists: Any = os.path.exists) -> dict[str, Any]:
    """The references, each flagged ``missing`` when its file is not on disk."""
    rows = []
    for name, path in pairs(raw):
        rows.append({"name": name, "path": path, "missing": not exists(path)})
    missing = [r["path"] for r in rows if r["missing"]]
    return {"references": rows, "count": len(rows), "missing": missing}


def same(a: str, b: str) -> bool:
    """Whether two paths name the same file (case and separators ignored)."""
    return os.path.normcase(os.path.normpath(a)) == os.path.normcase(
        os.path.normpath(b)
    )


def replace_request(
    document: Any, old: Any, new: Any, exists: Any = os.path.exists
) -> dict[str, str]:
    """The checked replacement.

    Raises:
        ValueError: For bad paths, a missing document or new file, mixed file
            types, or old and new the same.
    """
    doc = checked_path(document)
    old_path = checked_path(old, "old_reference")
    new_path = checked_path(new, "new_reference")
    if not exists(doc):
        raise ValueError(f"document_path {doc} does not exist.")
    if not exists(new_path):
        raise ValueError(f"new_reference {new_path} does not exist.")
    if (
        _KINDS[os.path.splitext(old_path)[1].casefold()]
        != _KINDS[os.path.splitext(new_path)[1].casefold()]
    ):
        raise ValueError("old_reference and new_reference must be the same file type.")
    if same(old_path, new_path):
        raise ValueError("new_reference must be a different file from old_reference.")
    return {"document": doc, "old": old_path, "new": new_path}


# ---- COM side ---------------------------------------------------------------------


def _app(adapter: Any) -> Any:
    from .com_utils import flag
    from .io import _sw_type_info

    app = _sw_type_info.flagged(adapter.swApp, "ISldWorks")
    flag(
        adapter,
        app,
        "GetDocumentDependencies2",
        "ReplaceReferencedDocument",
        "GetOpenDocumentByName",
    )
    return app


def read(adapter: Any, app: Any, path: str, all_levels: bool) -> dict[str, Any]:
    """A document's references read back."""
    raw = adapter._attempt(
        lambda: app.GetDocumentDependencies2(path, all_levels, False, False),
        default=None,
    )
    return {"document": path, **describe(raw)}


class SolidWorksDocumentReferencesMixin:
    """List and repoint document references."""

    swApp: Any
    _attempt: Any
    _handle_com_operation: Any

    async def list_references(
        self, document_path: str, all_levels: bool = False
    ) -> Any:
        """See ``SolidWorksAdapter.list_references``."""
        from .com_utils import run_clean
        from .simulation import _invalid

        try:
            path = checked_path(document_path)
            if not os.path.exists(path):
                raise ValueError(f"document_path {path} does not exist.")
        except ValueError as exc:
            return _invalid(str(exc))

        def _list() -> dict[str, Any]:
            return read(self, _app(self), path, bool(all_levels))

        return run_clean(self, "list_references", _list)

    async def replace_reference(
        self, document_path: str, old_reference: str, new_reference: str
    ) -> Any:
        """See ``SolidWorksAdapter.replace_reference``."""
        from .com_utils import run_clean
        from .simulation import _invalid

        try:
            request = replace_request(document_path, old_reference, new_reference)
        except ValueError as exc:
            return _invalid(str(exc))

        def _replace() -> dict[str, Any]:
            app = _app(self)
            doc = request["document"]
            if self._attempt(lambda: app.GetOpenDocumentByName(doc), default=None):
                raise RuntimeError(
                    f"{doc} is open in SOLIDWORKS; close it (close_model) and try "
                    "again: references are replaced in a closed file."
                )
            before = read(self, app, doc, False)
            if not any(same(r["path"], request["old"]) for r in before["references"]):
                listed = ", ".join(r["path"] for r in before["references"]) or "nothing"
                raise LookupError(
                    f"{doc} does not reference {request['old']}; it references: "
                    f"{listed}."
                )
            done = self._attempt(
                lambda: app.ReplaceReferencedDocument(
                    doc, request["old"], request["new"]
                ),
                default=False,
            )
            after = read(self, app, doc, False)
            paths = [r["path"] for r in after["references"]]
            if not done or not any(same(p, request["new"]) for p in paths):
                raise RuntimeError(
                    f"SOLIDWORKS did not replace {request['old']} with "
                    f"{request['new']} in {doc}."
                )
            return {**after, "replaced": request["old"], "with": request["new"]}

        return run_clean(self, "replace_reference", _replace)
