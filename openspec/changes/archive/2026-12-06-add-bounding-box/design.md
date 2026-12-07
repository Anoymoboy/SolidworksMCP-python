# Design

## Probe Findings

Measured on SOLIDWORKS 2025, 2026-12-06
(`spikes/references/probe_bounding_box.py`):

- `InsertGlobalBoundingBox(type, hidden, surfaces, status)` needs a
  by-reference long for `status`.
- Type 1 fits the smallest box; type 0 fits square to the plane selected
  first (status 1 and no feature without one).
- The size is written to the active configuration's custom properties
  "Total Bounding Box Length", "Width", "Thickness" and "Volume", linked to
  the feature; `Get4` with by-reference strings reads the evaluated values.
- A 40 x 10 x 5 mm bar turned 30 degrees: best fit 40 x 10 x 5 (2000 mm3),
  square to Top Plane 39.64 x 28.66 x 5 (5680.61 mm3).
- A part holds one: a second insert returns None.

## Decisions

### D1. Best fit unless a plane is named

`plane` left out is the best fit; "Top", "Front" and "Right" name the
standard planes.

### D2. One box per part

An existing box is refused by name, pointing to `delete_feature`, rather
than replaced.

### D3. Read the size back

The four configuration properties are read after a rebuild; one that does
not read as a number is an error.
