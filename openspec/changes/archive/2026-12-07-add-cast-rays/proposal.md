# Proposal

## Why

An agent could measure between entities it already knew, but not ask
"what does this line through the model hit?": where a surface is along a
direction, how thick a wall is at a point, whether a point is inside the
part, or which face to select at a given spot.

## What Changes

One new tool (362 → 363), beside `measure_entities`:

- **`cast_rays`**: cast up to 100 rays (origin and direction, mm) at the
  solid bodies of the active part; each ray's hits come back nearest
  first with the point, the distance along the ray, whether the ray enters
  or leaves material there, the face's outward normal and area, plus the
  ray's length inside material and whether it started inside.

Not in this change: assemblies, surface bodies, edge-only hits.

No breaking changes.

## Capabilities

### New Capabilities
- `tools/ray-casting`: rays cast at a part's solid bodies, hits read back.

## Impact

- A new `adapters/solidworks/ray_casting.py` mixin; every adapter layer
  and the mock; the tool in `tools/engineering_data.py`.
- A live test; docs, the skill, pitfalls and the API coverage map.
