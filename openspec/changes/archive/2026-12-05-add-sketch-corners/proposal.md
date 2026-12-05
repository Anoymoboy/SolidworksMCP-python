# Proposal

## Why

The sketch tools draw lines, arcs and shapes, and `add-sketch-edits` added
trim, extend and convert entities. Three edits most profiles need are still
missing:

- **Sketch fillet**: rounding the corner where two entities meet (a
  rounded rectangle, a bracket outline);
- **Sketch chamfer**: bevelling that corner by a distance and an angle, or
  two distances;
- **Split**: cutting an open entity in two at a point, so each piece can be
  dimensioned or constrained on its own.

The SOLIDWORKS type library (2025, read 2026-12-05) has
`ISketchManager.CreateFillet(Radius, ConstrainedCorners)`,
`ISketchManager.CreateChamfer(Type, Distance, AngleOrDist)` (both on the
selected entities or corner point) and
`ISketchManager.SplitOpenSegment(X, Y, Z)`.

## What Changes

Three new tools (267 → 270), each reading the sketch back with entity IDs
that stay valid, as the sketch edits do:

- **`sketch_fillet`**: round the corner between `entity` and `other` with
  `radius_mm`; the reply names the new arc and the trimmed lines.
- **`sketch_chamfer`**: bevel that corner by `distance_mm` and `angle_deg`
  (45 by default), or `distance_mm` and `distance2_mm`.
- **`sketch_split`**: split `entity` at `point_mm` (a sketch point on it);
  the reply names both pieces.

Also: the usage skill and the sketching catalog cover them; support levels,
hints and the error classifier know them.

Not in this change: fillets on several corners in one call, fillets that
keep a virtual sharp, splitting closed entities (circles, ellipses).

No breaking changes: existing tools are unchanged.

## Capabilities

### New Capabilities
- `tools/sketch-corners`: sketch fillet, chamfer and split, each read back.

### Modified Capabilities
- `agents/usage-skill`: the skill names the three edits.

## Impact

- `adapters/solidworks/sketch_edits.py` gains the three edits (it already
  rescans the sketch and keeps IDs); every adapter layer and the mock;
  tools in `tools/sketching.py`.
- Live tests against hand volumes of extruded profiles; docs, the skill,
  the pitfalls catalogue and the API coverage map.
