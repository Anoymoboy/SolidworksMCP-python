# tools/model-import Specification

## Purpose
Lets an agent open supplier geometry in neutral formats (STEP, IGES,
Parasolid) as SOLIDWORKS documents with real geometry, read back.

## Requirements
### Requirement: Neutral files are imported
The server SHALL register `import_model` (`file_path`, optional
`save_as`). It SHALL open the file as a part or assembly with real
geometry, make it active, and reply with its `document_type`,
`solid_body_count`, `volume_mm3` and `bounding_box_mm`, and the
SOLIDWORKS file written when `save_as` is given. A missing file, an
unsupported extension, a `save_as` of the wrong kind, and an import that
yields no geometry SHALL be errors; the user's 3D Interconnect setting
SHALL be left as it was.

#### Scenario: A STEP file round trip
- **WHEN** a 60 x 40 x 10 mm block is exported with `export_step`, closed,
  and imported with `import_model`
- **THEN** the result is a part with one solid body of 24000 mm^3 (0.1 %)
  and a 60 x 40 x 10 mm box

### Requirement: Every adapter layer exposes the import
The base adapter interface, circuit breaker, connection pool, mock adapter
and real adapter SHALL each expose `import_model`, the mock with the same
names and errors.

#### Scenario: Mock import
- **WHEN** the mock imports a .step file that exists
- **THEN** it reports a part of one body
