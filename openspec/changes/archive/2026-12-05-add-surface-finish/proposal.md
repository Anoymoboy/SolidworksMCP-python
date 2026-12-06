# Proposal

## Why

A machined part's drawing says how smooth each surface must be: a surface
finish symbol with the roughness (Ra), whether material must be removed,
and sometimes the method. The drawing tools add dimensions, hole callouts,
GD&T frames and datum tags, but no surface finish, so an agent cannot finish
a detail drawing of a machined part.

The SOLIDWORKS type library (2025, read 2026-12-05) has
`IModelDocExtension.InsertSurfaceFinishSymbol3` (type, leader, location,
lay, and the texts: machining allowance, production method, sampling
length, maximum and minimum roughness) and `ISFSymbol` to read it back.

## What Changes

One new tool (289 → 290):

- **`add_surface_finish`**: a surface finish symbol attached to the edge
  of a drawing view nearest a model point (picked as `add_dimension` picks
  edges): `roughness` (maximum Ra), optional `roughness_min`, `machining`
  (`required`, `prohibited` or `any`), `method`, `allowance` and
  `sampling_length`. The reply reads the symbol back from the view.

`analyze_drawing_annotations` already lists surface finish symbols.

Not in this change: lay direction symbols, symbols on faces or dimension
lines, GOST and ISO-2002 specific options, and editing a symbol.

No breaking changes.

## Capabilities

### New Capabilities
- `tools/surface-finish`: surface finish symbols on drawing edges, read
  back.

## Impact

- A new `adapters/solidworks/drawing_finish.py` mixin reusing the edge
  picking of `drawing_dimensions.py`; every adapter layer and the mock; the
  tool in `tools/drawing.py`.
- A live test on a plate drawing; docs, the skill's drawing reference,
  pitfalls and the API coverage map.
