"""Pack and Go: copy an assembly and every file it uses into one folder.

Measured live on SOLIDWORKS 2025 (``com-api-pitfalls.md`` #124):
``IModelDocExtension.GetPackAndGo`` lists only the top assembly, through the
comtypes vtable and through IDispatch, even after a reopen, so
``SavePackAndGo`` copied the assembly alone and the copy still pointed at the
original parts. The copy is therefore built from the calls the reference
tools already rely on (#77):

* ``ISldWorks.GetDocumentDependencies2(path, False, False, False)`` gives a
  file's direct references on disk; walking it level by level finds every
  file;
* the files are copied into the folder (one folder; a second file with the
  same name gets ``_2``, ``_3`` ...);
* ``ISldWorks.ReplaceReferencedDocument(copy, old, new)`` repoints each
  reference in each copied assembly or drawing (copies are closed files);
* the copy's references are read back: every one must be a file in the
  folder. While an original with the same file name is open, SOLIDWORKS
  reads the copy's reference back as that open file, although the copy holds
  the new path (it reads correctly once the original is closed, and the copy
  opens from the folder); those are reported in ``masked_by_open``.
"""

from __future__ import annotations

import os
import shutil
from typing import Any

from .document_references import _app, pairs, same

#: Files that can reference other files.
_PARENTS = {".sldasm", ".slddrw"}

# ---- pure helpers ------------------------------------------------------------------


def target_names(files: list[str], out_dir: str) -> dict[str, str]:
    """Where each file goes in ``out_dir``: its own name, or ``name_2`` on a clash."""
    taken: set[str] = set()
    plan: dict[str, str] = {}
    for path in files:
        stem, ext = os.path.splitext(os.path.basename(path))
        name, n = f"{stem}{ext}", 1
        while name.casefold() in taken:
            n += 1
            name = f"{stem}_{n}{ext}"
        taken.add(name.casefold())
        plan[path] = os.path.join(out_dir, name)
    return plan


def outside(refs: list[tuple[str, str]], out_dir: str) -> list[str]:
    """References that are not files in ``out_dir``."""
    return [
        path
        for _, path in refs
        if not same(os.path.dirname(path), out_dir) or not os.path.exists(path)
    ]


# ---- COM side ---------------------------------------------------------------------


def _refs(app: Any, path: str) -> list[tuple[str, str]]:
    """A file's direct references. A failed call raises: it is not "none"."""
    return pairs(app.GetDocumentDependencies2(path, False, False, False))


def _walk(app: Any, source: str) -> tuple[list[str], dict[str, list[str]]]:
    """Every file the source uses, in order, and each parent's direct references."""
    files, refs_of, queue = [source], {}, [source]
    while queue:
        doc = queue.pop(0)
        if os.path.splitext(doc)[1].casefold() not in _PARENTS:
            continue
        refs_of[doc] = [p for _, p in _refs(app, doc)]
        for path in refs_of[doc]:
            if not any(same(path, f) for f in files):
                files.append(path)
                queue.append(path)
    return files, refs_of


def _open_files(adapter: Any, app: Any, files: list[str]) -> dict[str, bool]:
    """The files open in SOLIDWORKS, each with whether it has unsaved changes."""
    from .com_utils import flag

    found = {}
    for path in files:
        doc = adapter._attempt(lambda p=path: app.GetOpenDocumentByName(p))
        if doc is None:
            continue
        flag(adapter, doc, "GetSaveFlag")
        found[path] = bool(
            adapter._attempt(lambda d=doc: d.GetSaveFlag(), default=False)
        )
    return found


def pack(adapter: Any, source: str, out_dir: str) -> dict[str, Any]:
    """Copy ``source`` and its files into ``out_dir`` and repoint the copies.

    Raises:
        RuntimeError: For missing or unsaved files, an assembly SOLIDWORKS
            lists no references for, a target that is one of the originals, a
            reference it did not repoint, or a copy that still points outside
            the folder.
    """
    app = _app(adapter)
    files, refs_of = _walk(app, source)
    if not refs_of.get(source):
        raise RuntimeError(
            f"SOLIDWORKS listed no files that {source} uses, so nothing was copied: "
            "the copy would open without its parts. Check it with list_references."
        )
    missing = [p for p in files if not os.path.exists(p)]
    if missing:
        raise RuntimeError(
            f"{len(missing)} file(s) the assembly uses are not on disk: "
            f"{', '.join(missing)}. Find them (list_references) first."
        )
    opened = _open_files(adapter, app, files)
    unsaved = [path for path, dirty in opened.items() if dirty]
    if unsaved:
        raise RuntimeError(
            "Save these first; Pack and Go copies files as saved: " + ", ".join(unsaved)
        )
    plan = target_names(files, out_dir)
    own = [copy for copy in plan.values() if any(same(copy, f) for f in files)]
    if own:
        raise RuntimeError(
            "target_dir holds files this assembly uses, which the copy would "
            f"replace; choose another folder: {', '.join(own)}."
        )
    os.makedirs(out_dir, exist_ok=True)
    for path, copy in plan.items():
        shutil.copy2(path, copy)
    relinked = 0
    for doc, refs in refs_of.items():
        for old in refs:
            new = next(plan[f] for f in plan if same(f, old))
            done = adapter._attempt(
                lambda d=plan[doc], o=old, n=new: app.ReplaceReferencedDocument(
                    d, o, n
                ),
                default=False,
            )
            if not done:
                raise RuntimeError(
                    f"SOLIDWORKS did not repoint {old} to {new} in {plan[doc]}."
                )
            relinked += 1
    checked, masked = 0, []
    for doc in refs_of:
        refs = _refs(app, plan[doc])
        if refs_of[doc] and not refs:
            raise RuntimeError(
                f"The copy {plan[doc]} lists no references, but {doc} does; the "
                "copy could not be checked."
            )
        stray = []
        for path in outside(refs, out_dir):
            if any(same(path, o) for o in opened):
                masked.append(path)
            else:
                stray.append(path)
        if stray:
            raise RuntimeError(
                f"The copy {plan[doc]} still uses files outside {out_dir}: "
                f"{', '.join(stray)}."
            )
        checked += len(refs)
    renamed = {
        path: os.path.basename(copy)
        for path, copy in plan.items()
        if os.path.basename(copy) != os.path.basename(path)
    }
    return {
        "source_assembly": source,
        "target_dir": out_dir,
        "source_files": files,
        "copied_files": sorted(plan.values()),
        "renamed": renamed,
        "relinked": relinked,
        "references_checked": checked,
        "masked_by_open": sorted(set(masked)),
    }
