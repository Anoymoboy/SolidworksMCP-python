# tools/file-conversion Specification

## Purpose
Converting SolidWorks files on disk to exchange and print formats, one file or a folder.

## Requirements

### Requirement: SolidWorks files on disk convert to another format
`convert_file_format` (`source_file`, `target_format`, optional `target_file`)
SHALL open the file, export it to the format and close it again, returning
`source_file`, `target_file`, `format`, `document_type`, `size_bytes` and
`was_open`. A file already open SHALL stay open, and the document active
before SHALL be active afterwards. The target SHALL be checked on disk; no
file or an empty file SHALL be an error. An unknown format, a file that is
not a part, assembly or drawing, a drawing to a model format, a model to pdf
or dwg, a target with the wrong extension and a missing file SHALL be
refused before anything is opened.

#### Scenario: A closed block to STEP
- **WHEN** a saved, closed 40 x 30 x 20 mm block is converted to step while
  an unsaved part is active
- **THEN** an ISO-10303-21 file is written, the block is not open
  afterwards and the unsaved part is still active

#### Scenario: An open part stays open
- **WHEN** a part that is already open is converted
- **THEN** `was_open` is true and the part is still open

### Requirement: A folder of SolidWorks files exports in one call
`batch_export` (`source_directory`, `output_directory`, `format_type`,
`file_patterns`, `recursive`) SHALL convert every matching file (at most
100), writing under the same sub-folders, skipping files whose type cannot
export the format, and reporting `exported`, `skipped`, `failed` and
`counts`. Sources that share a name SHALL each get a file of their own,
listed in `renamed`. A failing file SHALL not stop the others; the call SHALL be an
error only when no file was exported.

#### Scenario: Two blocks to STL
- **WHEN** a folder holds a 40 x 30 x 20 mm block and a 30 x 30 x 10 mm plate
  and is exported to stl
- **THEN** two STL files are written whose bounding boxes measure those sizes

### Requirement: Every adapter layer exposes file conversion
The base adapter interface, circuit breaker, connection pool, mock adapter
and real adapter SHALL each expose `convert_file_format` and `batch_export`.
