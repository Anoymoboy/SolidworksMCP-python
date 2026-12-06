# Proposal

## Why

`add_arc` needs the arc's centre. Drawings and part outlines often give
points on the arc instead: its two ends and one point between. An agent has
to work out the centre itself, and a slip gives the wrong arc.

The SOLIDWORKS type library (2025, read 2026-12-06) has
`ISketchManager.Create3PointArc`.

## What Changes

One new tool (306 → 307):

- **`add_arc_3_point`**: an arc from `start_mm` to `end_mm` through
  `through_mm` in the open sketch; the reply gives its centre, radius and
  length, the length checked against the sketch.

The dome feature, picked for this batch, has no working API route on
SOLIDWORKS 2025 (`IModelDoc2.InsertDome` runs and builds nothing); the
coverage map records it.

No breaking changes.

## Capabilities

### New Capabilities
- `tools/arc-3-point`: a 3-point arc in the open sketch.

## Impact

- A new `adapters/solidworks/sketch_arcs.py` mixin; every adapter layer and
  the mock; the tool in `tools/sketching.py`.
- A live test extruding a half disc; docs, pitfalls and the API coverage
  map.
