"""Print the active document without dialogs (add-print).

Measured live on SOLIDWORKS 2025 (``spikes/print/probe_print.py``;
``com-api-pitfalls.md`` #78):

* ``IModelDocExtension.PrintOut4(printer, file, spec)`` prints with no
  dialog, using ``GetPrintSpecification()``: by default only the current
  sheet (``PrintRange`` (2, 2) on sheet 2 of 2).
  ``ResetPrintRange()`` then ``AddPrintRange(first, last)`` picks sheets;
  only the last range added counts. ``NumberOfCopies`` repeats them.
* With a file name, a printer that writes files ("Microsoft Print to PDF")
  writes it there; without one it asks where to save.
* An unknown printer name raises nothing: the print goes to the default
  printer. Printers are checked against the installed ones first.
"""

from __future__ import annotations

import ntpath
import os
import re
import time
from contextlib import nullcontext
from typing import Any

from .output_files import checked_extension, replacing

#: How long to wait (s) for a file printer to write its file.
WAIT_SECONDS = 60.0
#: Ports that make a printer ask for a file name.
_FILE_PORTS = ("PORTPROMPT:", "FILE:")
#: What file printers write; anything else would replace a file of another kind.
_OUTPUT_EXTENSIONS = (".pdf", ".xps", ".oxps", ".prn", ".ps")

# ---- pure helpers ------------------------------------------------------------------


def sheets_request(value: Any) -> str | list[int]:
    """``"all"``, ``"current"`` or ``[first, last]`` (1-based).

    Raises:
        ValueError: For anything else.
    """
    if isinstance(value, str) and value.strip().casefold() in ("all", "current"):
        return value.strip().casefold()
    if (
        isinstance(value, (list, tuple))
        and len(value) == 2
        and all(isinstance(v, int) and not isinstance(v, bool) for v in value)
        and 1 <= value[0] <= value[1]
    ):
        return [int(value[0]), int(value[1])]
    raise ValueError('sheets must be "all", "current" or [first, last] (from 1).')


def print_request(
    printer: Any, sheets: Any, copies: Any, output_file: Any
) -> dict[str, Any]:
    """The checked request.

    Raises:
        ValueError: For a bad printer name, sheets, copies or file.
    """
    name = None
    if printer is not None:
        if not isinstance(printer, str) or not printer.strip():
            raise ValueError(
                "printer must be a printer's name, e.g. 'Microsoft Print to PDF'."
            )
        name = printer.strip()
    if isinstance(copies, bool) or not isinstance(copies, int) or not 1 <= copies <= 99:
        raise ValueError("copies must be a whole number from 1 to 99.")
    out = None
    if output_file is not None:
        if not isinstance(output_file, str) or not output_file.strip():
            raise ValueError(
                "output_file must be a full file path, e.g. C:\\out\\plate.pdf."
            )
        out = os.path.normpath(output_file.strip().strip('"'))
        if not (os.path.isabs(out) or ntpath.isabs(out)):
            raise ValueError(
                "output_file must be a full file path, e.g. C:\\out\\plate.pdf."
            )
        if not os.path.isdir(os.path.dirname(out)):
            raise ValueError(
                f"output_file's folder {os.path.dirname(out)} does not exist."
            )
        checked_extension(out, _OUTPUT_EXTENSIONS, "output_file")
    return {
        "printer": name,
        "sheets": sheets_request(sheets),
        "copies": copies,
        "output_file": out,
    }


def pick_printer(wanted: str | None, installed: list[str], default: str | None) -> str:
    """The installed printer to use (case ignored).

    Raises:
        LookupError: Naming the installed printers.
    """
    name = wanted or default
    for item in installed:
        if name and item.casefold() == name.casefold():
            return item
    raise LookupError(
        f"No printer named {name!r}; installed: {', '.join(installed) or 'none'}."
        if name
        else f"No default printer; installed: {', '.join(installed) or 'none'}."
    )


def pdf_pages(path: str) -> int | None:
    """How many pages a PDF file has; ``None`` when it is not a PDF."""
    try:
        with open(path, "rb") as handle:
            data = handle.read()
    except OSError:
        return None
    if not data.startswith(b"%PDF"):
        return None
    return len(re.findall(rb"/Type\s*/Page(?!s)", data))


def wait_for(path: str, seconds: float) -> int | None:
    """The file's size once it is written; ``None`` if it never appears."""
    waited = 0.0
    while waited < seconds:
        if os.path.exists(path) and os.path.getsize(path) > 0:
            time.sleep(1.0)  # let the printer finish writing
            return os.path.getsize(path)
        time.sleep(0.5)
        waited += 0.5
    return None


# ---- system printers ---------------------------------------------------------------


def installed_printers() -> list[str]:
    """The names of the printers Windows has."""
    import win32print

    flags = win32print.PRINTER_ENUM_LOCAL | win32print.PRINTER_ENUM_CONNECTIONS
    return [str(item[2]) for item in win32print.EnumPrinters(flags)]


def default_printer() -> str | None:
    """Windows' default printer."""
    import win32print

    try:
        return str(win32print.GetDefaultPrinter())
    except Exception:  # noqa: BLE001 - no default printer set
        return None


def printer_port(name: str) -> str:
    """The port a printer prints to (``PORTPROMPT:`` asks for a file)."""
    import win32print

    handle = win32print.OpenPrinter(name)
    try:
        return str(win32print.GetPrinter(handle, 2).get("pPortName") or "")
    finally:
        win32print.ClosePrinter(handle)


# ---- COM side ---------------------------------------------------------------------


class SolidWorksPrintingMixin:
    """Print the active document."""

    currentModel: Any
    _attempt: Any
    _handle_com_operation: Any

    async def print_document(
        self,
        printer: str | None = None,
        sheets: Any = "all",
        copies: int = 1,
        output_file: str | None = None,
    ) -> Any:
        """See ``SolidWorksAdapter.print_document``."""
        from ..base import AdapterResult, AdapterResultStatus
        from .com_utils import flag, run_clean
        from .io import _doc_type, _sw_type_info
        from .simulation import _invalid

        try:
            request = print_request(printer, sheets, copies, output_file)
        except ValueError as exc:
            return _invalid(str(exc))
        if not self.currentModel:
            return AdapterResult(
                status=AdapterResultStatus.ERROR, error="No active model"
            )
        drawing = _doc_type(self) == 3
        if not drawing and request["sheets"] != "all":
            return _invalid(
                "sheets applies to drawings; leave it out for a part or assembly."
            )

        def _print() -> dict[str, Any]:
            name = pick_printer(
                request["printer"], installed_printers(), default_printer()
            )
            port = printer_port(name)
            out = request["output_file"]
            if out is None and port.upper() in _FILE_PORTS:
                raise ValueError(
                    f"{name!r} prints to a file: give output_file, or it would stop "
                    "to ask where to save."
                )
            ext = _sw_type_info.flagged(self.currentModel, "IModelDoc2").Extension
            flag(self, ext, "GetPrintSpecification", "PrintOut4")
            spec = self._attempt(lambda: ext.GetPrintSpecification(), default=None)
            if spec is None:
                raise RuntimeError("SOLIDWORKS gave no print specification.")
            spec = _sw_type_info.flagged(spec, "IPrintSpecification")
            flag(self, spec, "ResetPrintRange", "AddPrintRange")
            count = int(self._attempt(lambda: spec.SheetCount, default=1) or 1)
            current = int(self._attempt(lambda: spec.CurrentSheet, default=1) or 1)
            wanted = request["sheets"]
            first, last = (
                (1, count)
                if wanted == "all"
                else (current, current)
                if wanted == "current"
                else (wanted[0], wanted[1])
            )
            if last > count:
                raise ValueError(
                    f"sheets {first}-{last} asks for more sheets than the drawing's "
                    f"{count}."
                )
            if drawing:
                self._attempt(lambda: spec.ResetPrintRange())
                self._attempt(lambda: spec.AddPrintRange(first, last))
            self._attempt(lambda: setattr(spec, "NumberOfCopies", request["copies"]))
            result: dict[str, Any] = {
                "printer": name,
                "sheets": [first, last] if drawing else None,
                "copies": request["copies"],
                "output_file": out,
            }
            with nullcontext(False) if out is None else replacing(out) as replaced:
                ext.PrintOut4(name, out or "", spec)
                if out is not None:
                    size = wait_for(out, WAIT_SECONDS)
                    if size is None:
                        raise RuntimeError(
                            f"{name!r} did not write {out}; check the printer prints "
                            "to a file (Microsoft Print to PDF does)."
                        )
                    result["file_size_bytes"] = size
                    result["pages"] = pdf_pages(out)
            if replaced:
                result["replaced_existing"] = True
            return result

        return run_clean(self, "print_document", _print)
