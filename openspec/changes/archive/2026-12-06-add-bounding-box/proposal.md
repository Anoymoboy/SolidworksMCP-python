# Proposal

## Why

Stock sizing and packaging need a part's overall size, and a turned part's
axis-aligned box overstates it. SOLIDWORKS' Bounding Box feature fits the
smallest box (or one square to a plane) and keeps its size as properties
that update with the model, but no tool could add one.

The SOLIDWORKS type library (2025, read 2026-12-06) has
`IFeatureManager.InsertGlobalBoundingBox`.

## What Changes

One new tool (353 → 354):

- **`add_bounding_box`**: a bounding box around the active part's bodies,
  best fit or square to a named plane, with its length, width, thickness
  and volume read back.

Not in this change: assemblies, editing a box in place.

No breaking changes.

## Capabilities

### New Capabilities
- `tools/bounding-box`: a bounding box reference feature, read back.

## Impact

- A new `adapters/solidworks/bounding_box.py` mixin; every adapter layer
  and the mock; the tool in `tools/modeling.py`.
- An unknown reference plane is now classified `not_found` for every tool.
- A live test on a turned bar; docs, the skill, pitfalls and the API
  coverage map.
