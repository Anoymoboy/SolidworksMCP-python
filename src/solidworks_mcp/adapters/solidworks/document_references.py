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
from collections.abc import Callable
from pathlib import Path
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


def server(path: str) -> str | None:
    """The computer a network path names, in lower case; ``None`` when local."""
    text = path.replace("/", "\\")
    if not text.startswith("\\\\"):
        return None
    parts = text[2:].split("\\")
    if parts[0] in ("?", "."):  # \\?\C:\part.sldprt or \\?\UNC\server\share
        parts = parts[1:]
        if parts and parts[0].endswith(":"):
            return None
        if len(parts) > 1 and parts[0].casefold() == "unc":
            parts = parts[1:]
    return parts[0].casefold() if parts else ""


def describe(
    raw: Any, exists: Any = os.path.exists, document: str = ""
) -> dict[str, Any]:
    """The references, each flagged ``missing`` when its file is not on disk.

    Looking for a file on a network path contacts the computer it names, and
    that name comes from inside the CAD file. A path on another server than
    ``document``'s is therefore not looked up: ``missing`` is ``None`` and
    ``network_path`` is true.
    """
    rows: list[dict[str, Any]] = []
    for name, path in pairs(raw):
        if server(path) not in (None, server(document)):
            rows.append(
                {"name": name, "path": path, "missing": None, "network_path": True}
            )
        else:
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
    """A document's references read back.

    A failed call raises: it must not read as "no references".
    """
    raw = app.GetDocumentDependencies2(path, all_levels, False, False)
    return {"document": path, **describe(raw, document=path)}


def _open_models(adapter: Any, app: Any) -> dict[str, Any]:
    """Index the session by full path, including loaded component documents."""
    from .com_utils import flag
    from .io import _coerce_dispatch_sequence

    flag(adapter, app, "GetDocuments")
    models = {}
    for model in _coerce_dispatch_sequence(app.GetDocuments()):
        flag(adapter, model, "GetPathName", "GetSaveFlag")
        if path := model.GetPathName():
            models[os.path.normcase(os.path.normpath(path))] = model
    return models


def batch_replace(
    document_path: str,
    replacements: list[dict[str, str]] | None,
    folder_map: dict[str, str] | None,
    all_levels: bool,
    opened: set[str],
    dependencies: Callable[[str], Any],
    replace: Callable[[str, str, str], bool],
) -> dict[str, Any]:
    """Plan the entire destination tree before the first write. Read each file twice."""

    root = checked_path(document_path)
    if (replacements is None) == (folder_map is None) or not (
        replacements or folder_map
    ):
        raise ValueError(
            "Invalid reference batch. Give exactly one nonempty replacements list or folder_map."
        )
    explicit = {}
    for item in replacements or []:
        swap = replace_request(root, item.get("old"), item.get("new"), os.path.isfile)
        key = os.path.normcase(swap["old"])
        if key in explicit:
            raise ValueError(f"Invalid reference batch. Duplicate source {key}.")
        explicit[key] = swap["new"]
    folders = {}
    for source, target in (folder_map or {}).items():
        if not Path(source).is_absolute() or not Path(target).is_absolute():
            raise ValueError("Invalid reference batch. Use absolute folder paths.")
        folders[Path(os.path.normpath(source))] = Path(target)

    pending = [root]
    plans: dict[str, dict[str, str]] = {}
    seen = set()
    unchanged = []
    matched = set()
    while pending:
        doc = pending.pop()
        key = os.path.normcase(doc)
        if key in seen:
            continue
        seen.add(key)
        if not os.path.isfile(doc):
            raise ValueError(f"document_path {doc} does not exist.")
        if key in opened:
            raise ValueError(
                f"{doc} is open in SOLIDWORKS; close it before replacing references."
            )
        changes: dict[str, str] = {}
        plans[doc] = changes
        sources = set()
        for _, old in pairs(dependencies(doc)):
            path = Path(old)
            source_key = os.path.normcase(os.path.normpath(old))
            new = explicit.get(source_key)
            if folders:
                new = next(
                    (
                        str(folders[parent] / path.name)
                        for parent in path.parents
                        if parent in folders
                    ),
                    None,
                )
            if new:
                target = replace_request(doc, old, new, os.path.isfile)["new"]
                matched.add(source_key)
                if source_key not in sources:
                    changes[old] = target
                    sources.add(source_key)
            else:
                unchanged.append(old)
                target = old
            if all_levels and target.lower().endswith(".sldasm"):
                pending.append(target)
        if sources.intersection(map(os.path.normcase, changes.values())):
            raise ValueError(
                f"Invalid reference batch. Overlapping sources and targets in {doc}."
            )
    if missing := explicit.keys() - matched:
        raise ValueError(f"Invalid reference batch. No reference to {sorted(missing)}.")

    return _apply_changes(plans, unchanged, opened, dependencies, replace)


def _apply_changes(
    plans: dict[str, dict[str, str]],
    unchanged: list[str],
    opened: set[str],
    dependencies: Callable[[str], Any],
    replace: Callable[[str, str, str], bool],
) -> dict[str, Any]:
    """Check both ends of each swap, even when the target was already referenced."""
    documents = []
    masked = []
    count = 0
    for doc, changes in plans.items():
        try:
            for old, new in changes.items():
                action = f"replacing {old} with {new} in {doc}"
                if not replace(doc, old, new):
                    raise RuntimeError(
                        f"SOLIDWORKS did not replace {old} with {new} in {doc}."
                    )
                count += 1
            action = f"checking {doc}"
            after = describe(dependencies(doc), document=doc)
            documents.append({"document": doc, **after})
            paths = {
                os.path.normcase(os.path.normpath(row["path"]))
                for row in after["references"]
            }
            for old, new in changes.items():
                if (
                    os.path.normcase(new) in paths
                    and os.path.normcase(old) not in paths
                ):
                    continue
                # The open file must actually occur in the dependency readback.
                mask = next(
                    (
                        p
                        for p in paths & opened
                        if same(os.path.basename(p), os.path.basename(new))
                        and not same(p, new)
                    ),
                    None,
                )
                if not mask:
                    raise RuntimeError(
                        f"SOLIDWORKS did not replace {old} with {new} in {doc}."
                    )
                masked.append(
                    {"document": doc, "old": old, "new": new, "reported": mask}
                )
        except Exception as exc:
            raise RuntimeError(
                f"Reference batch failed while {action}. {exc} Earlier changes remain on disk."
            ) from exc
    return {
        "replaced": count,
        "unchanged": unchanged,
        "masked_by_open": masked,
        "documents": documents,
    }


class SolidWorksDocumentReferencesMixin:
    """List and repoint document references."""

    swApp: Any
    _attempt: Any
    _handle_com_operation: Any
    currentModel: Any

    async def replace_references(
        self,
        document_path: str,
        replacements: list[dict[str, str]] | None = None,
        folder_map: dict[str, str] | None = None,
        all_levels: bool = False,
    ) -> Any:
        """See SolidWorksAdapter.replace_references."""
        from .com_utils import run_clean

        def _batch() -> dict[str, Any]:
            app = _app(self)
            return batch_replace(
                document_path,
                replacements,
                folder_map,
                all_levels,
                set(_open_models(self, app)),
                lambda doc: app.GetDocumentDependencies2(doc, False, False, False),
                app.ReplaceReferencedDocument,
            )

        return run_clean(self, "replace_references", _batch)

    async def save_assembly_references(self, file_path: str | None = None) -> Any:
        """Save silently with swSaveAsOptions_SaveReferenced and check dirty flags."""
        from .com_utils import flag, run_clean
        from .io import _byref_int

        def _save() -> dict[str, Any]:
            model = self.currentModel
            flag(
                self,
                model,
                "GetType",
                "GetPathName",
                "GetDependencies2",
                "GetSaveFlag",
                "Save3",
                "SaveAs4",
            )
            if (
                model is None
                or model.GetType() != 2
                or not (target := file_path or model.GetPathName())
            ):
                raise ValueError(
                    "save_references requires an active assembly and a path for its first save."
                )
            app = _app(self)

            def references() -> dict[str, Any]:
                opened = _open_models(self, app)
                return {
                    path: opened[key]
                    for _, path in pairs(model.GetDependencies2(True, True, False))
                    if (key := os.path.normcase(os.path.normpath(path))) in opened
                }

            refs = references()
            saved = [target, *(path for path, doc in refs.items() if doc.GetSaveFlag())]
            errors, warnings = _byref_int(), _byref_int()
            options = 1 | 4  # Silent | SaveReferenced
            ok = (
                model.SaveAs4(target, 0, options, errors, warnings)
                if file_path
                else model.Save3(options, errors, warnings)
            )
            if not ok or errors.value:
                raise RuntimeError(
                    f"Assembly save failed for {target} (errors {errors.value}, warnings {warnings.value})."
                )
            refs.update(references())
            refs[target] = model
            if dirty := [path for path, doc in refs.items() if doc.GetSaveFlag()]:
                raise RuntimeError(
                    f"Assembly save failed. Still modified: {', '.join(dirty)}."
                )
            return {
                "file_path": target,
                "saved_documents": saved,
                "warnings": warnings.value,
            }

        return run_clean(self, "save_assembly_references", _save)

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
