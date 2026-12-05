# Proposal

## Why

Supplier and customer geometry arrives as STEP or IGES. The server can
export those formats but not read them: `open_model` takes SOLIDWORKS files
only, so an agent cannot start from a neutral file, measure it, or put it in
an assembly. A standalone script (`src/utils/convert_step_to_sldprt.py`)
converts STEP files outside the server, and records that on SOLIDWORKS 2025
`OpenDoc6` refuses most STEP imports (`swFileRequiresRepairError`) even with
3D Interconnect off; it opens the file through the Windows shell instead.

The API coverage map also lists as missing several things the server has
done for a while (per-configuration properties, materials, macros, BOM
tables, edge geometry, per-body mass, the bounding box), which sends work to
the wrong places.

## What Changes

One new tool (279 → 280):

- **`import_model`**: open a STEP (.step, .stp), IGES (.igs, .iges) or
  Parasolid (.x_t, .x_b) file as a part or assembly, with real geometry
  (not a 3D Interconnect link), optionally saved as a SOLIDWORKS file
  (`save_as`). The reply reads the result back: document type, solid body
  count, volume and bounding box.

And the API coverage map is brought up to date: rows for work already done
point at the tools that do it.

Not in this change: import options (healing, units, surfaces only), DXF/DWG
import, and batch conversion (the script stays for that).

No breaking changes: existing tools are unchanged.

## Capabilities

### New Capabilities
- `tools/model-import`: open neutral CAD files as SOLIDWORKS documents,
  read back.

### Modified Capabilities
- `agents/usage-skill`: the skill names `import_model`.

## Impact

- A new `adapters/solidworks/model_import.py` mixin; every adapter layer and
  the mock; the tool in `tools/file_management.py`.
- Live tests against an exported block's volume; docs, the skill, the
  pitfalls catalogue and the API coverage map.
