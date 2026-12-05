# Design

## Context

`export_step` writes STEP files. `convert_step_to_sldprt.py` turns off 3D
Interconnect (user preference toggle 691), opens each STEP through the
Windows shell, polls `GetDocumentCount`, takes `ActiveDoc`, saves and
closes. `get_model_geometry_summary` reads volume, bodies and box.

What the probe must settle, on an exported 60 x 40 x 10 mm block:
- `ISldWorks.LoadFile4(path, "r", ImportStepData, errors)` and `OpenDoc6`
  with 3D Interconnect off: which one imports real geometry on this
  install;
- the shell route as the fallback: how long, and the document it leaves
  active;
- IGES and Parasolid through the same route;
- restoring the 3D Interconnect preference afterwards.

## Goals / Non-Goals

**Goals:** a neutral file opened with real geometry, read back, optionally
saved as SOLIDWORKS.
**Non-Goals:** import options, DXF/DWG, batch conversion.

## Decisions

### D1. Where the code goes

A new `model_import.py` mixin (pure helpers: formats, output paths; COM
side: the import and the read-back). The tool joins
`tools/file_management.py` beside `open_model`.

### D2. Inputs

`file_path` (an existing .step, .stp, .igs, .iges, .x_t or .x_b);
`save_as` (optional .sldprt or .sldasm path; the kind must match what was
imported).

### D3. The reply

`document_type` (part or assembly), `title`, `solid_body_count`,
`volume_mm3`, `bounding_box_mm`, `saved_as` (or None), and `route` (the
import call that worked).

### D4. The mock

The mock opens a canned 60 x 40 x 10 mm part for any supported file and
refuses other extensions and missing files.

## Risks / Trade-offs

- The 3D Interconnect preference is a user setting: it is restored after
  the import even when the import fails.

## Migration Plan

None: a new tool only.
