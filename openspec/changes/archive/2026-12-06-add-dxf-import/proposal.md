# Proposal

## Why

Profiles often arrive as 2-D DXF or DWG files from other CAD tools or
laser-cutting suppliers. `import_model` reads STEP, IGES and Parasolid
solids only; nothing brings a 2-D drawing in as a sketch to extrude.

`ISldWorks.GetImportFileData`, `IImportDxfDwgData` and `LoadFile4`
(`sldworks.tlb`, 2025, read 2026-12-06).

## What Changes

- **`import_dxf`** (new, 341 → 342): a DXF or DWG file into a new part as a
  sketch, in a given unit; segment counts and the sketch's size read back;
  the sketch left selected for `create_extrusion`; optional `save_as`.

Not in this change: importing into a drawing or an existing part, layer
choices, hatches and dimensions.

No breaking changes.

## Capabilities

### Modified Capabilities
- `tools/model-import`: DXF/DWG into a part sketch.

## Impact

- A new `adapters/solidworks/dxf_import.py` mixin (reading the sketch back
  through `get_sketch_geometry`); every adapter layer and the mock; the
  tool in `tools/file_management.py`.
- A live test (mm and inches, saved, extruded); docs, the skill, pitfalls
  and the API coverage map.
