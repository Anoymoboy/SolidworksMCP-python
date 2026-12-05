# Proposal

## Why

`add_mate` adds a mate and reports which components moved, but an agent
cannot see the mates already in an assembly, change one, or take one away.
An assembly opened from disk is a black box; a distance mate set wrong has
to be rebuilt from scratch; an over-defined assembly cannot be fixed.

The SOLIDWORKS type library (2025, read 2026-12-05) has the mate group in
the feature tree (its sub-features are the mates), `IMate2` (`Type`,
`Alignment`, `Flipped`, `MateEntity(i)` with each entity's
`ReferenceComponent`, `DisplayDimension` for a distance or angle), and the
usual feature deletion.

## What Changes

Three new tools (270 → 273):

- **`list_mates`**: every mate of the active assembly: its `name`, `type`
  (coincident, concentric, distance, angle...), `alignment`, `flipped`,
  the `components` it joins, its `distance_mm` or `angle_deg`, and whether
  it is suppressed.
- **`edit_mate`**: change a distance or angle mate's value, or flip its
  alignment; the reply reads the mate back and names the components that
  moved.
- **`delete_mate`**: delete a mate by name; the reply lists the mates left.

Also: the usage skill and the assembly catalog cover them; support levels,
hints and the error classifier know them.

Not in this change: editing a mate's entities or type, advanced and
mechanical mates (width, gear, slot...), mate errors and over-definition
diagnosis.

No breaking changes: existing tools are unchanged.

## Capabilities

### New Capabilities
- `tools/mate-editing`: list, edit and delete mates, each read back.

### Modified Capabilities
- `agents/usage-skill`: the skill names the three tools.

## Impact

- New `adapters/solidworks/mates.py` mixin; every adapter layer and the
  mock; tools in `tools/modeling.py` beside `add_mate`.
- Live tests on a two-block assembly; docs, the skill, the pitfalls
  catalogue and the API coverage map.
