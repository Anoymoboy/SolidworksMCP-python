# tools/export-formats Specification

## Purpose
Lets an agent export the active model to Parasolid and 3MF, each file read
back to show what was written.

## Requirements
### Requirement: Parasolid and 3MF files are exported and read back
The server SHALL register `export_parasolid` (`file_path` ending in
`.x_t` or `.x_b`) and `export_3mf` (`file_path` ending in `.3mf`). Each
SHALL write the active part or assembly and reply with the file's size;
`export_3mf` SHALL also reply with the package's unit, objects, vertex and
triangle counts and the mesh's bounding box in mm. A wrong extension, no
active model, and a file that is not written or does not read back SHALL be
errors.

#### Scenario: A Parasolid round trip
- **WHEN** a 60 x 40 x 10 mm block is exported with `export_parasolid` and
  imported back with `import_model`
- **THEN** the import is one body of 24000 mm^3

#### Scenario: A 3MF mesh
- **WHEN** the block is exported with `export_3mf`
- **THEN** the reply reads 12 triangles and a 60 x 40 x 10 mm box, in mm

### Requirement: The adapters export the new formats
The real and mock adapters' `export_file` SHALL take `parasolid` and `3mf`.

#### Scenario: Mock 3MF
- **WHEN** the mock exports to `.3mf`
- **THEN** the file reads back as a 60 x 40 x 10 mm mesh

### Requirement: ACIS, AMF, IFC and VDA-FS exports
The server SHALL register `export_sat`, `export_amf`, `export_ifc` and
`export_vda` (`file_path` with the matching extension). Each SHALL export
the active part or assembly and read the file back: the ACIS version; the
AMF unit, objects, vertices, triangles and bounding box; the IFC schema;
the VDA-FS version. A wrong extension SHALL be invalid input; a missing or
unreadable file an operation failure. VRML and eDrawings SHALL NOT be
offered: their export opens a modal dialog.

#### Scenario: A block in four formats
- **WHEN** a 60 x 40 x 10 mm block is exported to .sat, .amf, .ifc and .vda
- **THEN** ACIS 33, an AMF mesh of 12 triangles boxed 60 x 40 x 10 mm,
  IFC2X3 and VDA-FS 2.0 read back
