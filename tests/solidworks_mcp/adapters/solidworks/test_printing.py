"""Printing without dialogs (``printing``), pure and over fake COM.

The fakes follow the 2026-12-05 probe (com-api-pitfalls #78): ``PrintOut4``
with a print specification whose range is reset and set once; a file
printer writes the file it is given; Windows' printers are stubbed.
"""

from __future__ import annotations

import sys
import types
from pathlib import Path
from typing import Any

import pytest

from solidworks_mcp.adapters.base import AdapterResult, AdapterResultStatus
from solidworks_mcp.adapters.solidworks import io
from solidworks_mcp.adapters.solidworks import printing as pr

# ---- pure helpers ------------------------------------------------------------------


def test_sheets_request() -> None:
    assert pr.sheets_request(" ALL ") == "all"
    assert pr.sheets_request("current") == "current"
    assert pr.sheets_request((2, 3)) == [2, 3]
    for bad in ("some", [0, 1], [3, 2], [1], [True, 2], 2):
        with pytest.raises(ValueError, match="sheets must be"):
            pr.sheets_request(bad)


def test_print_request(tmp_path: Path) -> None:
    out = str(tmp_path / "a.pdf")
    made = pr.print_request(" Microsoft Print to PDF ", "all", 2, out)
    assert made == {
        "printer": "Microsoft Print to PDF",
        "sheets": "all",
        "copies": 2,
        "output_file": out,
    }
    assert pr.print_request(None, [1, 1], 1, None)["printer"] is None
    for args, message in (
        ((" ", "all", 1, None), "printer must be"),
        ((None, "all", 0, None), "copies must be"),
        ((None, "all", True, None), "copies must be"),
        ((None, "all", 1, ""), "output_file must be a full file path"),
        ((None, "all", 1, "a.pdf"), "output_file must be a full file path"),
        ((None, "all", 1, str(tmp_path / "no" / "a.pdf")), "folder .* does not exist"),
    ):
        with pytest.raises(ValueError, match=message):
            pr.print_request(*args)


def test_pick_printer() -> None:
    installed = ["OneNote", "Microsoft Print to PDF"]
    assert pr.pick_printer("microsoft print to pdf", installed, None) == installed[1]
    assert pr.pick_printer(None, installed, "OneNote") == "OneNote"
    with pytest.raises(
        LookupError, match="No printer named 'Laser'; installed: OneNote"
    ):
        pr.pick_printer("Laser", installed, None)
    with pytest.raises(LookupError, match="No default printer; installed: none"):
        pr.pick_printer(None, [], None)


def test_pdf_pages_and_wait(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(pr.time, "sleep", lambda s: None)
    pdf, text = tmp_path / "a.pdf", tmp_path / "a.txt"
    pdf.write_bytes(b"%PDF-1.7 /Type /Pages /Type /Page /Type/Page")
    text.write_bytes(b"hello")
    assert pr.pdf_pages(str(pdf)) == 2
    assert pr.pdf_pages(str(text)) is None
    assert pr.pdf_pages(str(tmp_path / "none.pdf")) is None
    assert pr.wait_for(str(pdf), 1.0) == pdf.stat().st_size
    assert pr.wait_for(str(tmp_path / "none.pdf"), 1.0) is None


def test_windows_printers(monkeypatch: pytest.MonkeyPatch) -> None:
    closed: list[Any] = []
    stub = types.SimpleNamespace(
        PRINTER_ENUM_LOCAL=2,
        PRINTER_ENUM_CONNECTIONS=4,
        EnumPrinters=lambda flags: [(0, "", "OneNote", ""), (0, "", "PDF", "")],
        GetDefaultPrinter=lambda: "PDF",
        OpenPrinter=lambda name: f"h-{name}",
        GetPrinter=lambda handle, level: {"pPortName": "PORTPROMPT:"},
        ClosePrinter=closed.append,
    )
    monkeypatch.setitem(sys.modules, "win32print", stub)

    assert pr.installed_printers() == ["OneNote", "PDF"]
    assert pr.default_printer() == "PDF"
    assert pr.printer_port("PDF") == "PORTPROMPT:" and closed == ["h-PDF"]

    def boom() -> str:
        raise RuntimeError("no default")

    stub.GetDefaultPrinter = boom
    assert pr.default_printer() is None


# ---- fake COM ----------------------------------------------------------------------


class _Spec:
    def __init__(self, doc: _Doc) -> None:
        self.doc = doc
        self.SheetCount, self.CurrentSheet, self.NumberOfCopies = 3, 2, 1
        self.ranges: list[tuple[int, int]] = []

    def ResetPrintRange(self) -> None:  # noqa: N802
        self.ranges = []

    def AddPrintRange(self, first: int, last: int) -> None:  # noqa: N802
        self.ranges = [(first, last)]


class _Ext:
    def __init__(self, doc: _Doc) -> None:
        self.doc = doc

    def GetPrintSpecification(self) -> Any:  # noqa: N802
        return None if self.doc.no_spec else self.doc.spec

    def PrintOut4(self, printer: str, path: str, spec: _Spec) -> None:  # noqa: N802
        first, last = spec.ranges[0] if spec.ranges else (1, 1)
        self.doc.jobs.append((printer, path, spec.ranges, spec.NumberOfCopies))
        if path and not self.doc.silent:
            pages = (last - first + 1) * spec.NumberOfCopies
            Path(path).write_bytes(b"%PDF-1.7 " + b"/Type /Page " * pages)


class _Doc:
    def __init__(self) -> None:
        self.no_spec = self.silent = False
        self.jobs: list[Any] = []
        self.spec = _Spec(self)
        self.Extension = _Ext(self)


class _Mixin(pr.SolidWorksPrintingMixin):
    def __init__(self) -> None:
        self.currentModel: Any = _Doc()

    def _attempt(self, fn: Any, default: Any = None) -> Any:
        try:
            return fn()
        except Exception:  # noqa: BLE001 - mirror the adapter
            return default

    def _handle_com_operation(self, name: str, fn: Any) -> Any:
        try:
            return AdapterResult(status=AdapterResultStatus.SUCCESS, data=fn())
        except Exception as exc:  # noqa: BLE001 - mirror the adapter
            return AdapterResult(
                status=AdapterResultStatus.ERROR, error=f"Error in {name}: {exc}"
            )


@pytest.fixture
def drawing(monkeypatch: pytest.MonkeyPatch) -> _Mixin:
    monkeypatch.setattr(io._sw_type_info, "flagged", lambda obj, name: obj)
    monkeypatch.setattr(
        "solidworks_mcp.adapters.solidworks.com_utils.flag", lambda *a: None
    )
    monkeypatch.setattr(io, "_doc_type", lambda adapter: 3)
    monkeypatch.setattr(pr, "installed_printers", lambda: ["Laser", "PDF"])
    monkeypatch.setattr(pr, "default_printer", lambda: "Laser")
    monkeypatch.setattr(
        pr, "printer_port", lambda name: "PORTPROMPT:" if name == "PDF" else "USB001"
    )
    monkeypatch.setattr(pr.time, "sleep", lambda s: None)
    monkeypatch.setattr(pr, "WAIT_SECONDS", 1.0)
    return _Mixin()


@pytest.mark.asyncio
async def test_to_a_pdf_file(drawing: _Mixin, tmp_path: Path) -> None:
    out = tmp_path / "plate.pdf"
    out.write_bytes(b"old")

    every = await drawing.print_document("pdf", "all", 1, str(out))
    pages = every.data["pages"]
    two = await drawing.print_document("PDF", [2, 3], 2, str(out))

    assert every.data["printer"] == "PDF" and every.data["sheets"] == [1, 3]
    assert pages == 3 and two.data["pages"] == 4
    assert drawing.currentModel.jobs[1][2:] == ([(2, 3)], 2)


@pytest.mark.asyncio
async def test_to_paper(drawing: _Mixin) -> None:
    sent = await drawing.print_document(sheets="current")

    assert sent.data == {
        "printer": "Laser",
        "sheets": [2, 2],
        "copies": 1,
        "output_file": None,
    }


@pytest.mark.asyncio
async def test_a_part(drawing: _Mixin, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(io, "_doc_type", lambda adapter: 1)

    sent = await drawing.print_document()
    refused = await drawing.print_document(sheets=[1, 1])

    assert sent.data["sheets"] is None and drawing.currentModel.spec.ranges == []
    assert "sheets applies to drawings" in (refused.error or "")


@pytest.mark.asyncio
async def test_refusals(drawing: _Mixin, tmp_path: Path) -> None:
    doc = drawing.currentModel
    out = str(tmp_path / "x.pdf")

    bad = await drawing.print_document(copies=0)
    unknown = await drawing.print_document("Plotter")
    asks = await drawing.print_document("PDF")
    many = await drawing.print_document("PDF", [1, 9], 1, out)
    doc.silent = True
    silent = await drawing.print_document("PDF", "all", 1, out)
    doc.no_spec = True
    no_spec = await drawing.print_document("PDF", "all", 1, out)
    drawing.currentModel = None
    nothing = await drawing.print_document()

    assert "copies must be" in (bad.error or "")
    assert "No printer named 'Plotter'; installed: Laser, PDF" in (unknown.error or "")
    assert "prints to a file: give output_file" in (asks.error or "")
    assert "more sheets than the drawing's 3" in (many.error or "")
    assert "did not write" in (silent.error or "")
    assert "gave no print specification" in (no_spec.error or "")
    assert nothing.error == "No active model"


def test_print_request_only_writes_print_files(tmp_path: Path) -> None:
    notes = tmp_path / "notes.txt"
    with pytest.raises(ValueError, match=r"output_file must end in \.pdf or \.xps"):
        pr.print_request(None, "all", 1, str(notes))
    assert pr.print_request(None, "all", 1, str(tmp_path / "a.XPS"))["output_file"]


@pytest.mark.asyncio
async def test_an_earlier_print_survives_a_failed_one(
    drawing: _Mixin, tmp_path: Path
) -> None:
    out = tmp_path / "plate.pdf"
    out.write_bytes(b"last good")
    drawing.currentModel.silent = True

    failed = await drawing.print_document("PDF", "all", 1, str(out))
    kept = out.read_bytes()
    drawing.currentModel.silent = False
    printed = await drawing.print_document("PDF", "all", 1, str(out))

    assert "did not write" in (failed.error or "") and kept == b"last good"
    assert printed.data["replaced_existing"] is True and printed.data["pages"] == 3
    assert [p.name for p in tmp_path.iterdir()] == ["plate.pdf"]
