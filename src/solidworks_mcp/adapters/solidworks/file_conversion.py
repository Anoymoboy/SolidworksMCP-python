"""Converting SolidWorks files on disk to another format (add-file-conversion).

Built from operations already measured live: ``open_model`` (``OpenDoc6``,
silent, then ``ActivateDoc3``), ``export_file`` (``SaveAs3`` with the format
taken from the file extension) and ``close_model``. A file that was already
open is exported where it is and left open; a file the conversion opened is
closed again, and the document that was active before is made active again,
also when the export fails or raises. It stays open when somebody changed it
meanwhile, or when its changes or its owner are not known. What could not be
put back is reported.
The written file is checked on disk: an export that leaves no file, or an
empty one, is a failure.
"""

from __future__ import annotations

import fnmatch
import os
from collections.abc import Awaitable
from dataclasses import dataclass
from typing import Any

from ..base import AdapterResult, AdapterResultStatus
from .document_identity import remember_session, restore_session, unsaved_problem
from .output_files import checked_extension

#: format -> (export_file format, extensions; the first is the default).
FORMATS: dict[str, tuple[str, tuple[str, ...]]] = {
    "step": ("step", (".step", ".stp")),
    "iges": ("iges", (".igs", ".iges")),
    "stl": ("stl", (".stl",)),
    "parasolid": ("parasolid", (".x_t", ".x_b")),
    "sat": ("sat", (".sat",)),
    "3mf": ("3mf", (".3mf",)),
    "amf": ("amf", (".amf",)),
    "ifc": ("ifc", (".ifc",)),
    "vda": ("vda", (".vda",)),
    "glb": ("glb", (".glb",)),
    "pdf": ("pdf", (".pdf",)),
    "dwg": ("dwg", (".dwg",)),
    "jpg": ("jpg", (".jpg",)),
}
ALIASES = {"stp": "step", "igs": "iges", "x_t": "parasolid", "x_b": "parasolid"}
#: Formats only a drawing exports, and formats a drawing cannot export.
DRAWING_ONLY = frozenset({"pdf", "dwg"})
DRAWING_FORMATS = DRAWING_ONLY | {"jpg"}
MODEL_FORMATS = (FORMATS.keys() - DRAWING_FORMATS) | {"gltf"}
MODEL_EXTENSIONS = {
    suffix: fmt
    for fmt, (_, suffixes) in FORMATS.items()
    if fmt in MODEL_FORMATS
    for suffix in suffixes
} | {".gltf": "gltf"}
EMPTY_SELECTION = "selected_only requires at least one selected entity"
#: ``export_file`` format -> the extensions it may write.
EXPORT_EXTENSIONS = {
    **dict(FORMATS.values()),
    "jpg": (".jpg", ".jpeg"),
    "gltf": (".gltf", ".glb"),
}


SOURCE_TYPES = {".sldprt": "Part", ".sldasm": "Assembly", ".slddrw": "Drawing"}
DEFAULT_PATTERNS = ("*.sldprt", "*.sldasm", "*.slddrw")
MAX_BATCH = 100


def export_selection(result: AdapterResult[Any]) -> dict[str, int]:
    """Reply fields an export keeps separate from its mesh measurements.

    The selection counts, and ``replaced_existing`` (True) when the export
    replaced a file.
    """
    meta = getattr(result, "metadata", None)
    if not isinstance(meta, dict):
        return {}
    replaced = {"replaced_existing": True} if meta.get("replaced_existing") else {}
    return {**meta.get("export_selection", {}), **replaced}


def checked_export_path(file_path: Any, format_type: str) -> str:
    """The absolute output path, with an extension that fits the format.

    SolidWorks takes the format from the extension, so ``part.sldprt`` given
    to a STEP export would write a native part over that file.

    Raises:
        ValueError: A blank path, or another extension.
    """
    wanted = EXPORT_EXTENSIONS[format_type.lower()]
    text = str(file_path or "").strip()
    if not text:
        raise ValueError(f"file_path must be a path ending in {' or '.join(wanted)}.")
    return checked_extension(os.path.abspath(text), wanted)


def format_name(target_format: Any) -> str:
    """The canonical format name.

    Raises:
        ValueError: An unknown format.
    """
    text = str(target_format or "").strip().lower().lstrip(".")
    name = ALIASES.get(text, text)
    if name not in FORMATS:
        raise ValueError(
            f"target_format must be one of: {', '.join(FORMATS)} (got {target_format!r})."
        )
    return name


def source_type(path: str) -> str:
    """``Part``, ``Assembly`` or ``Drawing`` from the file extension.

    Raises:
        ValueError: Not a SolidWorks document.
    """
    ext = os.path.splitext(path)[1].lower()
    if ext not in SOURCE_TYPES:
        raise ValueError(
            f"{path} is not a SolidWorks part, assembly or drawing "
            "(.sldprt, .sldasm, .slddrw)."
        )
    return SOURCE_TYPES[ext]


def check_pair(kind: str, fmt: str) -> None:
    """Refuse a format the document type cannot export.

    Raises:
        ValueError: A drawing to a model format, or a model to pdf / dwg.
    """
    if kind == "Drawing" and fmt not in DRAWING_FORMATS:
        raise ValueError(
            f"A drawing exports to {', '.join(sorted(DRAWING_FORMATS))}, not {fmt}."
        )
    if kind != "Drawing" and fmt in DRAWING_ONLY:
        raise ValueError(f"{fmt} is for drawings; a {kind.lower()} cannot export it.")


def target_path(source: str, fmt: str, target: str | None, folder: str | None) -> str:
    """The output path: ``target`` as given, else ``<folder or source folder>/<stem><ext>``.

    Raises:
        ValueError: A target whose extension does not fit the format.
    """
    extensions = FORMATS[fmt][1]
    if target:
        path = os.path.abspath(target)
        if os.path.splitext(path)[1].lower() not in extensions:
            raise ValueError(
                f"target_file must end in {' or '.join(extensions)} for {fmt}."
            )
        return path
    stem = os.path.splitext(os.path.basename(source))[0]
    return os.path.abspath(
        os.path.join(folder or os.path.dirname(source), stem + extensions[0])
    )


def free_target(target: str, source: str, taken: set[str]) -> str:
    """``target``, or a name of its own when this batch already wrote there.

    A part and an assembly often share a name: ``bracket.sldasm`` takes
    ``bracket.step`` and ``bracket.sldprt`` then goes to
    ``bracket_sldprt.step``. The name given is added to ``taken``.
    """
    stem, ext = os.path.splitext(target)
    kind = os.path.splitext(source)[1].lower().lstrip(".")
    name, n = target, 1
    while os.path.normcase(name) in taken:
        name = f"{stem}_{kind}{ext}" if n == 1 else f"{stem}_{kind}_{n}{ext}"
        n += 1
    taken.add(os.path.normcase(name))
    return name


def conversion_request(
    source_file: Any,
    target_format: Any,
    target_file: str | None = None,
    output_folder: str | None = None,
) -> dict[str, Any]:
    """The checked conversion: ``source``, ``kind``, ``format`` and ``target``.

    Raises:
        ValueError: A bad format, source type or target extension.
        FileNotFoundError: The source does not exist.
    """
    fmt = format_name(target_format)
    source = os.path.abspath(str(source_file or "").strip())
    kind = source_type(source)
    check_pair(kind, fmt)
    if not os.path.isfile(source):
        raise FileNotFoundError(f"There is no file {source}.")
    target = target_path(source, fmt, target_file, output_folder)
    return {"source": source, "kind": kind, "format": fmt, "target": target}


def batch_sources(
    directory: str, patterns: list[str] | tuple[str, ...], recursive: bool
) -> list[str]:
    """SolidWorks files in ``directory`` matching ``patterns``, sorted.

    Lock files SolidWorks leaves beside open documents (``~$name``) are
    skipped.

    Raises:
        FileNotFoundError: The directory does not exist.
    """
    root = os.path.abspath(directory)
    if not os.path.isdir(root):
        raise FileNotFoundError(f"There is no folder {root}.")
    wanted = [p.lower() for p in (patterns or DEFAULT_PATTERNS)]
    found = []
    for folder, dirs, files in os.walk(root):
        dirs.sort()
        if not recursive:
            dirs.clear()
        for name in sorted(files):
            lower = name.lower()
            if lower.startswith("~$"):
                continue
            if os.path.splitext(lower)[1] not in SOURCE_TYPES:
                continue
            if any(fnmatch.fnmatch(lower, p) for p in wanted):
                found.append(os.path.join(folder, name))
    return found


def _same(a: str | None, b: str | None) -> bool:
    return bool(a and b) and os.path.normcase(os.path.abspath(str(a))) == (
        os.path.normcase(os.path.abspath(str(b)))
    )


def _active(docs: list[dict[str, Any]]) -> dict[str, Any] | None:
    return next((d for d in docs if d.get("is_active")), None)


def _error(message: str) -> AdapterResult[dict[str, Any]]:
    return AdapterResult(status=AdapterResultStatus.ERROR, error=message)


@dataclass
class _Source:
    """The file under conversion, and whose it is to close."""

    path: str
    was_open: bool
    #: Only a successful open of a file that was not open yet sets these.
    opened: bool = False
    handle: Any = None


async def _problem(step: Awaitable[AdapterResult[Any]]) -> str | None:
    """Why an operation failed, whether it says so or raises; ``None`` if it did not."""
    try:
        result = await step
    except Exception as exc:
        return str(exc) or type(exc).__name__
    return None if result.is_success else result.error or "no reason was given"


class SolidWorksFileConversionMixin:
    """``convert_file_format`` and ``batch_export`` over the document tools."""

    open_model: Any
    close_model: Any
    export_file: Any
    list_open_documents: Any
    activate_document: Any

    def _written_size(self, path: str) -> int | None:
        """The size of the file the export wrote, or ``None``."""
        return os.path.getsize(path) if os.path.isfile(path) else None

    async def _open_documents(self) -> list[dict[str, Any]]:
        """Every open document.

        Raises:
            RuntimeError: They could not be listed.
        """
        listed = await self.list_open_documents()
        if not listed.is_success:
            raise RuntimeError(listed.error or "Could not list the open documents.")
        return list(listed.data or [])

    async def _convert(
        self,
        request: dict[str, Any],
        selected_only: bool,
        docs: list[dict[str, Any]],
        home: dict[str, Any] | None,
    ) -> dict[str, Any]:
        """Run one checked conversion, then go back to the session's own document.

        ``docs`` are the documents open before it and ``home`` the one to leave
        active.

        Raises:
            RuntimeError: An open or export that failed; the message goes on
                with what could not be closed or made active again.
        """
        session = remember_session(self)
        path = request["source"]
        source = _Source(path, any(_same(d.get("path"), path) for d in docs))
        try:
            try:
                done = await self._export_source(request, selected_only, source)
            except BaseException as exc:
                _, problems = await self._put_back(source, home)
                if problems and isinstance(exc, Exception):
                    raise RuntimeError(
                        ". ".join([str(exc).rstrip("."), *problems])
                    ) from exc
                raise
            closed, problems = await self._put_back(source, home)
        finally:
            restore_session(self, session)
        return {
            **done,
            "was_open": source.was_open,
            "closed": closed,
            **({"warnings": problems} if problems else {}),
        }

    async def _open_source(self, source: _Source) -> AdapterResult[Any]:
        """Open the file and note whether that made it the conversion's to close.

        Somebody else can open it after the documents were listed: then
        ``open_model`` only finds it, and it stays open.
        """
        result: AdapterResult[Any] = await self.open_model(source.path)
        if result.is_success:
            found = getattr(result.data, "properties", None) or {}
            already = found.get("already_open", False)
            source.was_open = already is True
            source.opened = already is False
            source.handle = getattr(self, "currentModel", None)
        return result

    async def _export_source(
        self, request: dict[str, Any], selected_only: bool, opening: _Source
    ) -> dict[str, Any]:
        """Bring the source up and export it.

        Raises:
            RuntimeError: Either failed, or no file was written.
        """
        source, target = request["source"], request["target"]
        if opening.was_open:
            problem = await _problem(self.activate_document(source))
        else:
            problem = await _problem(self._open_source(opening))
        if problem:
            raise RuntimeError(f"Could not open {source}: {problem}")
        try:
            exported = await self.export_file(
                target,
                FORMATS[request["format"]][0],
                **({"selected_only": True} if selected_only else {}),
            )
            problem = None if exported.is_success else exported.error
        except Exception as exc:
            exported, problem = None, str(exc)
        if exported is None or not exported.is_success:
            raise RuntimeError(
                f"Could not export {source} to {request['format']}: {problem}"
            )
        size = self._written_size(target)
        if not size:
            raise RuntimeError(f"SOLIDWORKS wrote nothing to {target} for {source}.")
        return {
            "source_file": source,
            "target_file": target,
            "format": request["format"],
            "document_type": request["kind"],
            **export_selection(exported),
            "size_bytes": size,
        }

    async def _put_back(
        self, source: _Source, home: dict[str, Any] | None
    ) -> tuple[bool | None, list[str]]:
        """Close the source if the conversion opened it, then make ``home`` active.

        Returns:
            Whether the source was closed (``None``: it was open before), and
            what went wrong. The second step is tried when the first fails.
        """
        closed, problems = None, []
        if not source.was_open:
            problem = await self._close_source(source)
            closed = problem is None
            if problem:
                problems.append(f"{source.path} {problem}")
        name = home.get("path") or home.get("title") if home else None
        if name and not (_same(name, source.path) and await self._is_active(name)):
            problem = await _problem(self.activate_document(name))
            if problem:
                problems.append(f"{name} could not be made active again: {problem}")
        return closed, problems

    async def _active_entry(self, path: str) -> dict[str, Any] | None:
        """The listed document at ``path``, if it is the active one now."""
        active = _active(await self._open_documents())
        return active if active and _same(active.get("path"), path) else None

    async def _is_active(self, path: str) -> bool:
        """Whether the document at ``path`` is open and the active one."""
        try:
            return await self._active_entry(path) is not None
        except Exception:
            return False

    async def _close_source(self, source: _Source) -> str | None:
        """Close the document the conversion opened and no other.

        An export can leave another document active, so the source is made
        active first. ``_close_unchanged`` then checks it once more.

        Returns:
            What went wrong, if anything.
        """
        try:
            docs = await self._open_documents()
        except Exception as exc:
            return f"{'was left' if source.opened else 'may still be'} open: {exc}"
        mine = next((d for d in docs if _same(d.get("path"), source.path)), None)
        if mine is None:
            return None
        if not source.opened:
            return "was left open: it is not certain that this conversion opened it"
        problem = None
        if not mine.get("is_active"):
            problem = await _problem(self.activate_document(source.path))
        if not problem:
            problem = await _problem(self._close_unchanged(source.path, source.handle))
        return f"was left open: {problem}" if problem else None

    async def _close_unchanged(self, source: str, opened: Any) -> AdapterResult[Any]:
        """Close ``source`` only while it is active and known to have no changes.

        This one goes by ``unsaved_changes`` in the list of documents. The
        SolidWorks adapter has its own, which checks and closes in one operation.
        """
        mine = await self._active_entry(source)
        if mine is None:
            return _error("another document stayed active")
        problem = unsaved_problem(mine.get("unsaved_changes"))
        return _error(problem) if problem else await self.close_model(False)

    async def convert_file_format(
        self,
        source_file: str,
        target_format: str,
        target_file: str | None = None,
        *,
        selected_only: bool = False,
    ) -> AdapterResult[dict[str, Any]]:
        """Convert one SolidWorks file on disk to ``target_format``.

        Returns:
            AdapterResult[dict[str, Any]]: ``source_file``, ``target_file``,
            ``format``, ``document_type``, ``size_bytes``, ``was_open`` and
            ``closed``; ``warnings`` when the file could not be closed or the
            document that was active could not be made active again.
        """
        try:
            request = conversion_request(source_file, target_format, target_file)
            docs = await self._open_documents()
            return AdapterResult(
                status=AdapterResultStatus.SUCCESS,
                data=await self._convert(request, selected_only, docs, _active(docs)),
            )
        except (ValueError, FileNotFoundError, RuntimeError, OSError) as exc:
            return _error(str(exc))

    async def batch_export(
        self,
        source_directory: str,
        output_directory: str,
        target_format: str,
        patterns: list[str] | None = None,
        recursive: bool = False,
        *,
        selected_only: bool = False,
    ) -> AdapterResult[dict[str, Any]]:
        """Convert every matching SolidWorks file in a folder to one format.

        Files are written to ``output_directory`` under the same relative
        folders. Drawings are skipped for model formats and models for
        drawing formats; a file that fails is reported and the rest go on.
        Sources that share a name each get their own file (``free_target``).

        Returns:
            AdapterResult[dict[str, Any]]: ``exported``, ``skipped``,
            ``failed`` (each per file), ``renamed`` (source to file name,
            for a shared name), ``format`` and ``counts``; ``warnings`` as
            :meth:`convert_file_format`, for every exported file.
        """
        try:
            fmt = format_name(target_format)
            sources = batch_sources(
                source_directory, patterns or list(DEFAULT_PATTERNS), recursive
            )
        except (ValueError, FileNotFoundError) as exc:
            return _error(str(exc))
        if not sources:
            return _error(
                f"No SolidWorks files match {list(patterns or DEFAULT_PATTERNS)} in "
                f"{os.path.abspath(source_directory)}."
            )
        if len(sources) > MAX_BATCH:
            return _error(
                f"{len(sources)} files match; at most {MAX_BATCH} per batch_export. "
                "Narrow the patterns or split the folder."
            )
        try:
            # After a file that could not be closed, "the active document" is that
            # file: the one to go back to is the one from before the batch.
            home = _active(await self._open_documents())
        except RuntimeError as exc:
            return _error(str(exc))
        root = os.path.abspath(source_directory)
        out_root = os.path.abspath(output_directory)
        exported: list[dict[str, Any]] = []
        skipped: list[dict[str, str]] = []
        failed: list[dict[str, str]] = []
        renamed: dict[str, str] = {}
        taken: set[str] = set()
        for source in sources:
            folder = os.path.join(
                out_root, os.path.relpath(os.path.dirname(source), root)
            )
            try:
                check_pair(source_type(source), fmt)
            except ValueError as exc:
                skipped.append({"source_file": source, "reason": str(exc)})
                continue
            try:
                os.makedirs(folder, exist_ok=True)
                request = conversion_request(source, fmt, None, folder)
                target = free_target(request["target"], source, taken)
                if target != request["target"]:
                    renamed[source] = os.path.basename(target)
                request["target"] = target
                docs = await self._open_documents()
                exported.append(await self._convert(request, selected_only, docs, home))
            except (ValueError, FileNotFoundError, RuntimeError, OSError) as exc:
                failed.append({"source_file": source, "error": str(exc)})
        data = {
            "format": fmt,
            "source_directory": root,
            "output_directory": out_root,
            "exported": exported,
            "skipped": skipped,
            "failed": failed,
            "renamed": renamed,
            "counts": {
                "matched": len(sources),
                "exported": len(exported),
                "skipped": len(skipped),
                "failed": len(failed),
            },
        }
        warnings = [text for row in exported for text in row.get("warnings", ())]
        if warnings:
            data["warnings"] = warnings
        if not exported and failed:
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error=(
                    f"No file was exported to {fmt}: {failed[0]['source_file']}: "
                    f"{failed[0]['error']}"
                ),
                data=data,
            )
        return AdapterResult(status=AdapterResultStatus.SUCCESS, data=data)
