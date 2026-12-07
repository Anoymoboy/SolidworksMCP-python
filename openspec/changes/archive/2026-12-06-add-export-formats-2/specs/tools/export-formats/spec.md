## ADDED Requirements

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
