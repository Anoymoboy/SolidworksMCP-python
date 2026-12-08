## Why

`convert_file_format` and `batch_export` have been registered since the first
release but no adapter implements them: every call returns `not_supported`.
Turning a folder of parts into STEP or STL for a supplier, or one drawing into
a PDF, takes an agent three tools per file (`open_model`, an `export_*` tool,
`close_model`) and leaves SolidWorks with whatever it opened.

## What Changes

- `convert_file_format` (`source_file`, `target_format`, optional
  `target_file`) opens a part, assembly or drawing silently, exports it, and
  closes it again; a file that was already open stays open, and the document
  that was active before is active again. The written file is checked on
  disk.
- `batch_export` (`source_directory`, `output_directory`, `format_type`,
  `file_patterns`, `recursive`) does that for every matching file (at most
  100), keeping sub-folders, skipping drawings for model formats and models
  for drawing formats, and reporting each file exported, skipped or failed.
- Formats: step, iges, stl, parasolid, sat, 3mf, amf, ifc, vda, glb, jpg for
  parts and assemblies; pdf, dwg, jpg for drawings.
- Support level: planned → stable for both.

## Capabilities

### New Capabilities
- `tools/file-conversion`: converting SolidWorks files on disk.

## Impact

- New `adapters/solidworks/file_conversion.py` (a mixin over the document
  tools, shared by the real adapter and the mock), the wrapper adapters,
  `tools/file_management.py`, `tools/export.py`, the error classifier, docs.
