# Design

## Context

`PyWin32Adapter.export_file` maps a format name to a check and saves with
`SaveAs3(path, 0, Silent)`; SOLIDWORKS picks the format from the extension.
`import_model` reads Parasolid back.

## Probe Findings

Measured on SOLIDWORKS 2025, 2026-12-05
(`spikes/export/probe_export_formats.py`), a 60 x 40 x 10 mm block:

- `SaveAs3` writes `.x_t` (7026 bytes, text starting with the
  `**PARASOLID` banner), `.x_b` (6571 bytes) and `.3mf` (8302 bytes), but
  returns 0 even when the file is written: success is judged by the file.
- Both Parasolid files import back with `import_model` as one body of
  24000 mm^3 with a 60 x 40 x 10 mm box.
- The 3MF is a zip with `3D/3dmodel.model` (`unit="millimeter"`), one
  object whose mesh has 8 vertices and 12 triangles, plus a thumbnail.
- `.sat` (ACIS) is written too; left for later.

## Decisions

### D1. Where the code goes

Pure readers in `adapters/solidworks/export_formats.py`
(`read_3mf(path)`, `read_parasolid(path)`), used by the tools after
`export_file`. `export_file` (real and mock) gains `parasolid` and `3mf`.

### D2. Inputs

`file_path`, ending in `.x_t` / `.x_b` or `.3mf` (the tool checks the
extension before exporting).

### D3. The reply

Both: `file_path`, `format`, `file_size_bytes`. Parasolid: `encoding`
(text or binary) and `header_ok` for text. 3MF: `unit`, `objects`,
`vertices`, `triangles`, `bounding_box_mm` (from the vertices, in mm).
A file not written, or one that does not read back, is an error.

### D4. The mock

The mock writes a small valid file for each (a 60 x 40 x 10 mm box mesh
for 3MF).

## Risks / Trade-offs

None beyond the existing export path.

## Migration Plan

None: new tools only.
