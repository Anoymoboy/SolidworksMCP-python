# Design

## Probe Findings

Measured on SOLIDWORKS 2025, 2026-12-06
(`spikes/sketch_edits/probe_intersection.py`), a 60 x 40 x 10 mm plate
centred on the origin, a sketch on the Right Plane (x = 0):

- With the sketch open, `SelectByID2("", "FACE", x, y, z, ...)` picked only
  the bottom face of four (points on the sketch plane are ambiguous).
- Picked as `IFace2` handles by point (`part_features.resolve_faces`) and
  selected with `IEntity.Select4(append, null)`, all four selected;
  `Sketch3DIntersections()` then added four lines: 40, 40, 10 and 10 mm.
- With the top face alone it added one 40 mm line.

## Decisions

### D1. Faces by handle

Faces are resolved by point (as `list_faces` points) and selected as
entities, never by `SelectByID2` coordinates.

### D2. Reported like Convert Entities

The new segments are registered and the sketch is read back through the
sketch edit helpers (`rekey`): `segments`, `added`, plus `faces`. Nothing
added (a face the plane does not cut) is an error.
