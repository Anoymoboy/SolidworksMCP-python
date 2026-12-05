# Design

## Context

`io.py` adds mates (`AddMate5`) and reads component transforms before and
after to report which components moved (`_component_transforms`). Features
are walked with `FirstFeature` / `GetNextFeature`; `features.py` deletes a
feature by name.

What the probe must settle:
- how to reach the mates: the `MateGroup` feature's sub-features, their
  type names, and `GetSpecificFeature2` giving `IMate2`;
- `IMate2.Type` and `Alignment` codes, `MateEntity(i).ReferenceComponent`;
- a distance or angle mate's value through `DisplayDimension` and
  changing it (`IDimension.SetSystemValue3` or the feature data), then
  rebuilding; `Flipped`;
- deleting a mate by name, and whether the freed component stays put;
- whether a mate is suppressed (`IFeature.IsSuppressed2`).

## Probe Findings

Measured on SOLIDWORKS 2025, 2026-12-05 (`spikes/assembly/probe_mates.py`),
two 40 x 30 x 20 mm blocks, the first fixed:

- **Listing:** the `MateGroup` feature's sub-features (`GetFirstSubFeature`
  / `GetNextSubFeature`) are the mates (`MateCoincident`,
  `MateDistanceDim`, `MatePlanarAngleDim`...). `GetSpecificFeature2` gives
  `IMate2`: `Type` (swMateType_e: 0 coincident, 5 distance, 6 angle...),
  `Alignment`, `Flipped`, `GetMateEntityCount` and
  `MateEntity(i).ReferenceComponent.Name2`. `IsSuppressed2(1, None)`
  returns a tuple, one flag per configuration.
- **Value:** `IMate2.DisplayDimension.GetDimension2(0)` is the mate's
  dimension (`D1@Distance1@...`); `SystemValue` is metres or radians.
- **Edit:** `IDimension.SetSystemValue3(value, 2, None)` returns 0, then
  `EditRebuild3`: a 15 mm distance set to 30 moved block 2 by 15 mm (z 5 to
  20); a 30 degree angle set to 60 read back 60 (the block rotated in
  place, so moves are judged by the whole transform, not the origin).
- **Flip:** `IMate2.Flipped = True` and a rebuild put block 2 30 mm on the
  other side (z -40).
- **Delete:** selecting the mate and `EditDelete` removes it (via
  `delete_feature`, which then counts no feature removed: mates are not in
  its count); the block stays where it was.

## Goals / Non-Goals

**Goals:** mates listed with their components and values; a distance or
angle changed and the move read back; a mate deleted.
**Non-Goals:** changing a mate's entities or type; mechanical mates.

## Decisions

### D1. Where the code goes

A new `mates.py` mixin with pure helpers (type names, validation) and the
COM side. Tools join `tools/modeling.py` beside `add_mate`.

### D2. Inputs

- `list_mates`: none.
- `edit_mate`: `name`, then `distance_mm` (distance mates), `angle_deg`
  (angle mates) and/or `flip`; at least one.
- `delete_mate`: `name`.

### D3. The reply

`list_mates`: `mates` (each `name`, `type`, `alignment`, `flipped`,
`components`, `distance_mm`, `angle_deg`, `suppressed`) and `count`.
`edit_mate`: the mate read back and `moved_components`. `delete_mate`:
the deleted `name` and the `mates` left.

### D4. The mock

The mock records the mates `add_mate` makes and lists, edits and deletes
them with the same names and errors.

## Risks / Trade-offs

- A value the other mates cannot satisfy makes the rebuild fail; the edit is
  undone and reported.

## Migration Plan

None: new tools only.
