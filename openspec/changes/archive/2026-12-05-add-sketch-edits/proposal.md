# Proposal

## Why

The sketch tools draw (lines, arcs, circles, rectangles, splines), pattern,
mirror and offset, but cannot edit what is drawn or reuse the model:

- **Trim and extend.** A profile built from overlapping lines (a rectangle
  with a slot cut into one side, two lines that should meet at a corner)
  cannot be cleaned up: there is no trim, no corner trim and no extend, so an
  agent redraws everything or leaves open, overlapping contours a feature
  refuses.
- **Convert entities.** A sketch cannot pick up the edges of an existing
  face (a boss on a face's outline, a cut that follows an edge), so the agent
  re-enters coordinates it read from `list_edges`, and the sketch is not tied
  to the model.

The SOLIDWORKS type library (2025, read 2026-12-05) has the calls:
`ISketchManager.SketchTrim(Option, X, Y, Z)` (`swSketchTrimChoice_e`:
closest 0, corner 1, two entities 2, entity point 3, entities 4, outside 5,
inside 6), `SketchExtend(X, Y, Z)` and `SketchUseEdge3(Chain, InnerLoops)`.

## What Changes

Three new tools (259 → 262):

- **`sketch_trim`**: in the open sketch, `mode` `closest` removes the piece
  of an entity (by its ID) at a point up to the nearest intersections;
  `corner` trims or extends two entities until they meet.
- **`sketch_extend`**: extends an entity from the end nearest a point to the
  next entity.
- **`sketch_convert_entities`**: projects a face's edges (a model point on
  the face) or chosen edges (model points on each) into the open sketch.

Every reply rescans the open sketch: each segment's `id`, `kind`, ends and
length (sketch mm), the IDs `added` and `removed`. Segments that did not
change keep their IDs, so an agent's references stay valid.

Not in this change: trimming with a sketch-wide box (outside/inside), split
entities, convert in 3D sketches, offset of model edges.

## Capabilities

### New Capabilities
- `tools/sketch-edits`: trimming, extending and converting entities in the
  open sketch, with the sketch read back.

### Modified Capabilities
- `agents/usage-skill`: the sketch section names the three tools.

## Impact

- **Touches COM/adapter code.** New adapter methods on the base interface,
  the circuit-breaker and connection-pool wrappers, the mock adapter and a
  new mixin (`adapters/solidworks/sketch_edits.py`) using the existing
  sketch entity registry. All COM calls stay on the connect thread.
- Tools: `tools/sketching.py`; `tool_hints.py`, `support_levels.py`,
  `error_classifier.py`.
- Docs: the sketching catalog page, tool counts, API coverage and the usage
  skill.
- Tests: unit tests on the mock and fake COM at 100 % coverage; live tests
  that read the sketch back and check the feature built from it.
