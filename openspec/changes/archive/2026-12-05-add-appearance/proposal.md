# Proposal

## Why

Parts carry colour: a red handle, a clear cover, one painted face. An agent
can set a material but not how the model looks, so it cannot colour a part,
pick out one body, or mark a face.

The SOLIDWORKS type library (2025, read 2026-12-05) has
`MaterialPropertyValues` on `IModelDoc2` and `IFace2`,
`MaterialPropertyValues2` on `IBody2`, and `RemoveMaterialProperty` /
`RemoveMaterialProperty2` to take a body's or face's colour off.

## What Changes

One new tool (295 → 296):

- **`set_appearance`**: colour the active part, the body through a model
  point, or the face through a model point: `color` as "#RRGGBB" or
  [r, g, b] (0 to 255), `transparency` 0 to 1; "none" removes a body's or
  face's own colour. The colour is read back.

Not in this change: textures and render materials (`.p2m`), component
colours in assemblies, and per-configuration colours.

No breaking changes.

## Capabilities

### New Capabilities
- `tools/appearance`: part, body and face colours, read back.

## Impact

- A new `adapters/solidworks/appearance.py` mixin; every adapter layer and
  the mock; the tool in `tools/engineering_data.py`.
- A live test on a two-body part; docs, pitfalls and the API coverage map.
