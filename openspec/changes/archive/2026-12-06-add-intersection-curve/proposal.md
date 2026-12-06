# Proposal

## Why

A section outline, a cut path or a rib profile often follows where a plane
cuts the model. SOLIDWORKS draws those lines with Intersection Curve; the
sketch tools can convert edges but cannot intersect a sketch plane with
faces.

The SOLIDWORKS type library (2025, read 2026-12-06) has
`IModelDoc2.Sketch3DIntersections`, which adds the intersection of the
selected entities into the open sketch.

## What Changes

One new tool (302 → 303):

- **`sketch_intersection_curve`**: the curves where the open sketch's
  plane cuts the faces through the given model points, added to the
  sketch and read back like `sketch_convert_entities`.

Not in this change: intersections between two surfaces outside a sketch
plane, and 3D sketch intersections.

No breaking changes.

## Capabilities

### New Capabilities
- `tools/intersection-curve`: intersection curves into the open sketch.

## Impact

- A new `adapters/solidworks/sketch_intersect.py` mixin using the sketch
  edit helpers; every adapter layer and the mock; the tool in
  `tools/sketching.py`.
- A live test on a plate; docs, pitfalls and the API coverage map.
