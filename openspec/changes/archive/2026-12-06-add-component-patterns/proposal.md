# Proposal

## Why

Assemblies repeat parts: a row of bolts, blades round a hub, a left and a
right bracket. An agent can insert components one at a time but cannot
pattern them or mirror them, so it places each copy by hand and loses the
link between them.

The SOLIDWORKS type library (2025, read 2026-12-06) has
`IFeatureManager.FeatureLinearPattern5` and `FeatureCircularPattern5`
(which work on components in an assembly) and
`IAssemblyDoc.MirrorComponents3`.

## What Changes

Three new tools (303 → 306):

- **`pattern_components_linear`**: components repeated along a component
  edge, `count` in all, `spacing_mm` apart, `reverse` to go the other way.
- **`pattern_components_circular`**: components repeated round a component
  edge used as the axis, spread over `angle_deg`.
- **`mirror_components`**: mirrored copies about a plane (no new files).

Each reply gives every new instance's centre of mass.

Not in this change: patterns driven by a part's feature pattern, a sketch
or a curve, opposite-hand mirrored parts (new files), and editing a
pattern.

No breaking changes.

## Capabilities

### New Capabilities
- `tools/component-patterns`: linear and circular component patterns and
  mirrored copies.

## Impact

- A new `adapters/solidworks/component_patterns.py` mixin using the
  per-component mass properties for centres; every adapter layer and the
  mock; the tools in `tools/modeling.py`.
- A live test on a block assembly; docs, pitfalls and the API coverage
  map. Linked values are recorded as having no API route.
