# Design

## Probe Findings

Measured on SOLIDWORKS 2025, 2026-12-05 (`spikes/print/probe_print.py`), a
plate drawing with two sheets, printed to "Microsoft Print to PDF" with an
output file:

- `GetPrintSpecification()`: 1 copy, `PrintRange` (2, 2), `SheetCount` 2,
  `CurrentSheet` 2: by default only the current sheet prints.
- `PrintOut4(printer, file, spec)` returned after about 2 s, no dialog;
  the PDF held one page.
- `ResetPrintRange()` then `AddPrintRange(1, 2)` printed 2 pages;
  `AddPrintRange(2, 2)` then `(1, 1)` kept only the last range;
  `NumberOfCopies = 2` printed sheet 1 twice.
- A printer name that does not exist raised nothing: the job went to the
  default printer (the PDF printer wrote the file anyway).
- The PDF printer's port is `PORTPROMPT:`: without a file name it asks
  where to save.

## Decisions

### D1. Printers checked first

The printer must be one Windows lists (`win32print.EnumPrinters`); an
unknown name is refused, listing the installed ones, so a job never goes to
a printer nobody asked for.

### D2. No dialog, ever

A printer on a `PORTPROMPT:` or `FILE:` port needs `output_file`;
without it the tool refuses before printing.

### D3. One range

`sheets` is all, the current sheet, or one [first, last] range; a range
past the last sheet is refused. Parts and assemblies print their current
view; `sheets` is for drawings.

### D4. Read back what can be read

A file is waited for and its size and PDF page count reported; a job sent
to paper is reported as sent.
