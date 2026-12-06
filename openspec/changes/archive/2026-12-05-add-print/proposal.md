# Proposal

## Why

A finished drawing is often printed: on paper for the shop, or to a PDF
printer with the page setup the printer uses. `export_pdf` saves a PDF, but
an agent cannot send a document to a printer, pick sheets or copies, or use
a printer the user has set up.

The SOLIDWORKS type library (2025, read 2026-12-05) has
`IModelDocExtension.PrintOut4(printer, file, specification)`, documented as
printing "without any dialogs", and `IPrintSpecification` for sheets and
copies.

## What Changes

One new tool (298 → 299):

- **`print_document`**: print the active drawing, part or assembly to an
  installed printer (Windows' default when none is named): drawing
  `sheets` ('all', 'current' or [first, last]), `copies`, and
  `output_file` for a printer that prints to a file (required for one that
  would ask where to save, such as Microsoft Print to PDF). A file is read
  back: its size and PDF page count.

Not in this change: page setup (paper size, orientation, scale), colour
settings, and printing several documents at once.

No breaking changes.

## Capabilities

### New Capabilities
- `tools/print`: print the active document without dialogs.

## Impact

- A new `adapters/solidworks/printing.py` mixin; every adapter layer and
  the mock; the tool in `tools/export.py`.
- A live test printing a two-sheet drawing to the local PDF printer; docs,
  pitfalls and the API coverage map.
