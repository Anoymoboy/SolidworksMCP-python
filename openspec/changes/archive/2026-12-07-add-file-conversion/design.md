## Context

Every piece is already measured live: `open_model` (`OpenDoc6` silent, then
`ActivateDoc3`), `export_file` (`SaveAs3` with the format from the
extension; `ISTLExportData` for STL), `close_model`, `list_open_documents`
and `activate_document`.

## Decisions

- **Compose, do not add COM.** The mixin only calls those adapter methods,
  so the same code runs on the real adapter and the mock (which overrides
  only how a written file is measured).
- **Leave SolidWorks as it was.** The open documents are listed first; a
  file already open is activated and left open, a file the conversion
  opened is closed, and the previously active document is activated again.
- **Check the file, not the return value.** `SaveAs3` can report success
  without writing; the target is removed first and its size read after.
- **Batch keeps going.** A file that fails is reported with its error and
  the next one is converted; the batch is an error only when nothing was
  exported.
- **Refuse what cannot work before opening anything.** An unknown format,
  a non-SolidWorks file, a drawing to a model format, a model to pdf/dwg,
  or a target whose extension does not fit the format.

## Risks

- A file with missing references may open with warnings and export
  partially; the size check catches only an empty result.
