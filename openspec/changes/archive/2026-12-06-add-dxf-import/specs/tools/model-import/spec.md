## ADDED Requirements

### Requirement: DXF and DWG files import as a part sketch
The server SHALL register `import_dxf` (`file_path` .dxf or .dwg, `unit` mm,
cm, m, in or ft, optional `save_as` .sldprt). It SHALL make a new part with
the file's geometry in a sketch, read back as segment counts by kind and
the sketch's width and height in mm, and leave the sketch selected so
`create_extrusion` uses it. Another extension, an unknown unit, a missing
file and an import with no sketch SHALL be errors. Every adapter layer
SHALL expose it.

#### Scenario: A plate profile
- **WHEN** a DXF of a 60 x 40 mm rectangle with an r 5 mm circle is imported
  in mm and extruded 10 mm
- **THEN** the sketch has 4 lines and 1 arc, 60 x 40 mm, and the body is
  23 214.6 mm^3; read in inches the sketch is 1 524 x 1 016 mm
