# Proposal

## Why

Receivers ask for formats beyond STEP, IGES, Parasolid and 3MF: ACIS for
ACIS-kernel CAD, AMF for additive manufacturing, IFC for BIM tools and
VDA-FS for automotive suppliers. The coverage map lists OBJ, SAT, AMF, VRML
and eDrawings as missing.

## What Changes

New tools (337 → 341), each exporting through `SaveAs3` and reading the
file back:
- **`export_sat`**: ACIS, version read back.
- **`export_amf`**: AMF, unit, mesh counts and box read back.
- **`export_ifc`**: IFC, schema read back.
- **`export_vda`**: VDA-FS, version read back.

Not offered (measured): OBJ (not written), VRML and eDrawings (modal
dialogs that stall SOLIDWORKS).

No breaking changes.

## Capabilities

### Modified Capabilities
- `tools/export-formats`: ACIS, AMF, IFC and VDA-FS exports.

## Impact

- `export_formats.py` gains readers and mock files; `export_file` accepts
  the formats; the tools in `tools/export.py`.
- A live test of the block in all four; docs, pitfalls and the API
  coverage map.
