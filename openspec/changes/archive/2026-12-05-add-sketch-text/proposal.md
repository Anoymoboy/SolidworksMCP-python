# Proposal

## Why

Parts carry lettering: a part number, a logo, an arrow label, engraved or
raised. The sketch tools draw lines, arcs, splines and shapes, but no
text, so an agent cannot letter a part.

The SOLIDWORKS type library (2025, read 2026-12-05) has
`IModelDoc2.InsertSketchText` (position, text, alignment, flip, mirror,
width and spacing) and `ISketchText` with its `ITextFormat` (height, font,
bold, italic) to read and set the format.

## What Changes

One new tool (290 → 291):

- **`add_sketch_text`**: text in the open sketch at a sketch point:
  `text`, `x`, `y`, optional `height` (mm), `font`, `bold`, `italic`. The
  reply reads the text back: its string, position, height, font and how
  many edges it has. Extruding the sketch (boss or cut) raises or engraves
  it.

Not in this change: text along a curve, alignment and mirroring, width and
spacing factors, and editing text already placed.

No breaking changes.

## Capabilities

### New Capabilities
- `tools/sketch-text`: text in a sketch, read back.

## Impact

- A new `adapters/solidworks/sketch_text.py` mixin; every adapter layer
  and the mock; the tool in `tools/sketching.py`.
- A live test that engraves and raises text on a plate; docs, the skill's
  sketch guidance, pitfalls and the API coverage map.
