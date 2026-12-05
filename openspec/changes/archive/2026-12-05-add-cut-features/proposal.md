# Proposal

## Why

The modeling tools remove material only with `create_cut_extrude`. A groove
turned into a shaft, a slot or channel that follows a curve, and a tapered
pocket all need the revolved, swept or lofted cut. The boss versions exist
(`create_revolve`, `create_sweep`, `create_loft`); the cuts do not, so an
agent has to fall back on VBA or build the shape as a separate body and
subtract it.

The SOLIDWORKS type library (2025, read 2026-12-05) has the calls on
`IFeatureManager`:
- `FeatureRevolve2(..., IsCut = True, ...)` with the sketch (and its
  centreline) selected;
- `InsertCutSwept5` (22 arguments) with the profile selected under mark 1
  and the path under mark 4, or a circular profile of a given diameter and
  the path alone;
- `InsertCutBlend` (12 arguments) with the profiles selected under mark 1,
  in order.

## What Changes

Three new tools (264 → 267), each reporting the `measured_change` block the
part feature tools give (volume and body count before and after), so a cut
SOLIDWORKS accepted without removing anything is caught and deleted:

- **`create_cut_revolve`**: revolve a closed sketch with a centreline to cut,
  `angle_deg` (360 by default), one or both directions.
- **`create_cut_sweep`**: sweep a closed profile sketch along a path sketch
  to cut, or a circle of `circular_diameter_mm` along the path with no
  profile sketch.
- **`create_cut_loft`**: loft a cut through two or more closed profile
  sketches, in order.

Also: the usage skill and the modeling catalog cover them; support levels,
hints and the error classifier know them.

Not in this change: thin cuts, cuts up to a surface or vertex, twist and
guide curves on swept cuts, guide curves and tangency on lofted cuts, and
assembly-level cuts.

No breaking changes: existing tools are unchanged.

## Capabilities

### New Capabilities
- `tools/cut-features`: revolved, swept and lofted cuts, each checked by
  the volume it removes.

### Modified Capabilities
- `agents/usage-skill`: the skill names the three cuts.

## Impact

- New `adapters/solidworks/cut_features.py` mixin; every adapter layer and
  the mock; tools in `tools/part_features.py`.
- Live tests against hand volumes; docs, the skill, the pitfalls catalogue
  and the API coverage map.
