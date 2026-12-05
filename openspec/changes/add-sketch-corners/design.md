# Design

## Context

`sketch_edits.py` edits the open sketch: it checks entity IDs, selects the
entities, calls the sketch manager, rescans the sketch and re-keys the
registry so IDs survive (`rekey`), and refuses an edit that changed nothing.

What the probe must settle:
- `CreateFillet` and `CreateChamfer`: whether selecting the two entities is
  enough (or the shared point is needed), what `ConstrainedCorners` and the
  chamfer `Type` codes do, and what is returned;
- `SplitOpenSegment`: sketch or model coordinates, and whether the entity
  must be selected;
- how the pieces read back (the arc's radius and the lines' new lengths).

## Goals / Non-Goals

**Goals:** a corner filleted or chamfered and an entity split, each read
back with stable IDs and judged by a hand volume when the profile is
extruded.
**Non-Goals:** several corners at once, closed entities, virtual sharps.

## Decisions

### D1. Where the code goes

The three edits join `SolidWorksSketchEditsMixin` and reuse `_edit`
(selection, rescan, re-key, the no-change check). Tools join
`tools/sketching.py` beside `sketch_trim`.

### D2. Inputs

- `sketch_fillet`: `entity`, `other`, `radius_mm` (positive).
- `sketch_chamfer`: `entity`, `other`, `distance_mm`, then `angle_deg`
  (default 45, between 0 and 90) or `distance2_mm`, not both.
- `sketch_split`: `entity`, `point_mm` (a sketch point on it).

### D3. The reply

As the other sketch edits: the edited entities, `added` and `removed`
IDs, and every segment with its length.

### D4. The mock

The mock fillets two lines meeting at a corner (shortening each by the
radius and adding an arc), chamfers them (shortening each by the
distances), and splits a line at a point on it.

## Risks / Trade-offs

- Two lines that do not meet cannot be filleted; the error says so and the
  sketch is unchanged.

## Migration Plan

None: new tools only.
