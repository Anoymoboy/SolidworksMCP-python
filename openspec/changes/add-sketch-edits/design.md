# Design

## Context

`adapters/solidworks/sketch.py` draws into the open sketch and registers each
entity (`adapter._register_sketch_entity(prefix, entity)` gives IDs such as
`Line_1`); `sketch_mirror` / `sketch_offset` select entities by ID. Sketch
coordinates are mm in the sketch plane (`AddToDB` on while a sketch is open).

What the probe must settle:
- whether `SketchTrim` / `SketchExtend` take the pick point in sketch or
  model coordinates, and whether the entity must be selected first;
- what a closest trim leaves (the entity shortened, or split into two
  segments) and what happens to the old segment object;
- `SketchTrim` corner mode: two selected entities and a pick point on the
  side to keep;
- `SketchUseEdge3` with a selected face (and with edges): the new segments
  and whether they are construction or fixed (`On Edge` relations);
- reading the open sketch back: `GetSketchSegments`, each segment's type
  (`ISketchSegment.GetType`), ends (`ISketchLine.GetStartPoint2` / arcs) and
  `GetLength`.

## Goals / Non-Goals

**Goals:** trim, corner trim, extend and convert entities with the sketch
read back and IDs kept stable. **Non-Goals:** box trims, splitting, 3D
sketches.

## Decisions

### D1. Module and tools

`adapters/solidworks/sketch_edits.py` (pure helpers, then
`SolidWorksSketchEditsMixin`); tools in `tools/sketching.py`.

### D2. IDs stay valid

Before an edit the registry's entities are described (kind and ends); after
it the open sketch is rescanned. A segment whose kind and ends match a
registered entity keeps that ID; any other segment is registered with a new
ID; an ID whose entity is gone is removed. The reply lists every segment
(`id`, `kind`, `start_mm`, `end_mm`, `length_mm`) and the IDs `added` and
`removed`.

### D3. Inputs

`sketch_trim`: `entity` (ID), `point_mm` (sketch [x, y] on the piece to
remove), `mode` `closest` (default) or `corner` with `other` (the second
ID; the point is then on the side to keep). `sketch_extend`: `entity`,
`point_mm` near the end to extend. `sketch_convert_entities`: `face_point_mm`
(a model point on a face, as `list_faces` reports) or `edge_points_mm`
(model points on edges). An edit that changes nothing is an error.

### D4. The mock

The mock keeps lines in the open sketch (ends) and trims, extends and
converts them geometrically (lines only; a converted face gives the canned
block's 60 x 40 outline), with the same IDs, read-back and errors.

## Risks / Trade-offs

- **Ambiguous picks.** A pick point near two entities trims the wrong one;
  the entity ID is selected first and the reply's segments show the result.

## Migration Plan

Additive. Rollback is reverting the change.

## Open Questions

Listed in Context; answered in "Probe Findings" before group 2.
