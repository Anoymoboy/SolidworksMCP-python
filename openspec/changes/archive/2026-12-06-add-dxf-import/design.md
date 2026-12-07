# Design

## Probes (2026-12-06, `spikes/import/probe_dxf.py`, `probe_dxf_module.py`)

A DXF R12 written by the probe: four LINEs (60 x 40 mm) and a CIRCLE
(r 5 mm at 30, 20), `$INSUNITS` 4.

- `GetImportFileData` gave the data; `data.ImportMethod = 2` raised "can not
  be set" and reading it gave a bound method: the property takes a sheet
  name. `Invoke(1, 0, PROPERTYGET, 1, "")` read 1, `Invoke(2, ...)` -1.
- Without the method set, `LoadFile4` opened an empty part. With method 2
  and unit 0 put through `Invoke`: a part with sketch "Model", 4 lines and
  1 circle.
- In inches the same file read 1 524 x 1 016 mm.
- `create_extrusion` after the import failed: the sketch was not selected.
  Selected (and recorded as the last sketch), it extruded 10 mm to
  23 214.6 mm^3.

## Decisions

- Part sketch only; the unit is the caller's (DXF R12 files often carry
  none).
- The sketch is read back with `get_sketch_geometry`: counts by kind and the
  width and height from its points (a full circle by its centre and
  radius).
