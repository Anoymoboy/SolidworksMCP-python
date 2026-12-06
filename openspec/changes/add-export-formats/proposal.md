# Proposal

## Why

The export tools write STEP, IGES, STL, PDF, DWG and images. Two formats
people ask for are missing: Parasolid (`.x_t` / `.x_b`), the native kernel
format many CAD systems and CAM tools read without translation loss, and
3MF, the additive manufacturing format that carries units and a clean mesh
(where STL has neither). `import_model` already reads Parasolid, so a
round trip is possible.

## What Changes

Two new tools (283 → 285), each reading its file back:

- **`export_parasolid`**: the active part or assembly to `.x_t` (text) or
  `.x_b` (binary); the reply gives the file's size and checks its header.
- **`export_3mf`**: the active part or assembly to `.3mf`; the reply reads
  the package back: units, object count, vertex and triangle counts, and
  the mesh's bounding box in mm.

`export_file` takes `parasolid` and `3mf` as formats.

Not in this change: ACIS (`.sat`), OBJ, AMF and VRML export, mesh quality
options, 3MF colours and materials.

No breaking changes: existing tools are unchanged.

## Capabilities

### New Capabilities
- `tools/export-formats`: Parasolid and 3MF export, each read back.

## Impact

- `adapters/solidworks/export_formats.py` (reading the files back); the
  real adapter's and the mock's `export_file` take the new formats; tools
  in `tools/export.py`.
- Live tests: a block exported to Parasolid and imported back (volume), and
  to 3MF (its mesh box); docs and the API coverage map.
