# Design

## Context

Sketch tools run with a sketch open (`currentSketchManager`); the sketch
edit mixin refuses with "No active sketch" otherwise.

## Probe Findings

Measured on SOLIDWORKS 2025, 2026-12-05
(`spikes/sketch_text/probe_sketch_text.py`):

- `IModelDoc2.InsertSketchText(x, y, 0, "AB", 0, 0, 0, 100, 100)` in an
  open Front Plane sketch returns an `ISketchText`. `Text` reads "AB",
  `GetCoordinates()` the point (metres), `GetEdges()` the outline edges (29
  for "AB"). The sketch counts the text as one segment.
- The format comes from `GetTextFormat()`: 3.175 mm Century Gothic by
  default on this template. Setting `CharHeight` and `TypeFaceName` on it
  and calling `SetTextFormat(False, format)` once changes the text; read
  back 10 mm Arial, and the extruded text is 10.0 mm tall.
- Extruding the closed sketch 2 mm makes one body per letter outline
  ("AB": 2 bodies). A 1 mm cut of "MCP" on a 60 x 40 x 10 mm plate removes
  7.7 mm3.
- An unknown font name (`NoSuchFontXyz`) is accepted and read back as
  given; Windows draws a substitute (30 edges for "AB"). Bold and italic
  set the same way read back True.
- A `ForceRebuild3` between closing the sketch and extruding made the
  extrusion fail; the tool does not rebuild.

## Decisions

### D1. Where the code goes

`adapters/solidworks/sketch_text.py`: pure helpers (checking the inputs,
describing the text) and a mixin with `add_sketch_text`, run through the
sketch edit mixin's guard so it needs an open sketch. The tool goes in
`tools/sketching.py`.

### D2. Format

Height, font, bold and italic are set on the text's own format with one
`SetTextFormat(False, ...)` only when asked; the reply always reads the
format back. A font name is not checked (SOLIDWORKS accepts any and
Windows substitutes); text that comes out with no edges is an error.

### D3. Reply

`text`, `position_mm`, `height_mm`, `font`, `bold`, `italic` and
`edge_count`.
