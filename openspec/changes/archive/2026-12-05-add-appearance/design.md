# Design

## Context

`part_features.resolve_faces` finds the face through a model point (the
pick `list_faces` points use).

## Probe Findings

Measured on SOLIDWORKS 2025, 2026-12-05
(`spikes/appearance/probe_appearance.py`), two separate 20 x 20 x 10 mm
blocks extruded from one sketch:

- `IModelDoc2.MaterialPropertyValues` reads nine numbers: red, green,
  blue, ambient, diffuse, specular, shininess, transparency, emission
  (0.792, 0.82, 0.933, 1, 1, 0.5, 0.312, 0, 0 on the template).
- Written as a plain tuple through late binding it becomes all zeros;
  written as a typed `VT_ARRAY | VT_R8` it reads back exactly.
- `IBody2.MaterialPropertyValues2` and `IFace2.MaterialPropertyValues`
  take the same typed write; a body or face without its own colour reads
  `None`. All three survive `ForceRebuild3`.
- After a rebuild `GetBodies2` returned the bodies in another order.
- `IBody2.RemoveMaterialProperty(1, None)` and
  `IFace2.RemoveMaterialProperty2(1, None)` return True and the colour
  reads `None` again.

## Decisions

### D1. Picked by a point

A body is the body of the face through the point; the order of
`GetBodies2` is not stable.

### D2. Lighting kept plain

Ambient 1, diffuse 1, specular 0.5, shininess 0.4, emission 0: the
template's look with the colour and transparency asked for.

### D3. Read back

The reply reads the colour again and must match the request (or be gone
after a removal); otherwise the call fails.
