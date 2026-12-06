# Proposal

## Why

An assembly drawing or a set of assembly instructions usually shows the
parts pulled apart: an exploded view. The server can build, mate, list and
balloon assemblies, but it cannot explode one, so an agent cannot show how
the parts go together.

The SOLIDWORKS type library (2025, read 2026-12-05) has
`IAssemblyDoc.CreateExplodedView`, `IConfiguration.AddExplodeStep2`
(distance, direction index, reverse, ...) with the components selected,
`GetNumberOfExplodeSteps` / `GetExplodeStep` (`IExplodeStep`: components,
distance, direction), `DeleteExplodeStep`, and
`IAssemblyDoc.ShowExploded2` to explode or collapse.

## What Changes

Four new tools (285 → 289):

- **`add_explode_step`**: move one or more components a distance along an
  assembly axis (x, y or z, either way) as a new explode step; the reply
  reads every step back and the components' positions while exploded.
- **`list_explode_steps`**: the active configuration's explode steps (name,
  components, distance, direction) and whether the assembly is shown
  exploded.
- **`delete_explode_step`**: delete a step by name; the rest read back.
- **`set_exploded`**: explode or collapse the assembly view.

Not in this change: rotation steps, radial steps, directions along an edge
or face, sub-assembly explodes, and explode lines.

No breaking changes: existing tools are unchanged.

## Capabilities

### New Capabilities
- `tools/exploded-views`: explode steps added, listed and deleted; the view
  exploded and collapsed, each read back.

### Modified Capabilities
- `agents/usage-skill`: the assembly workflow names the explode tools.

## Impact

- A new `adapters/solidworks/exploded_views.py` mixin; every adapter layer
  and the mock; tools in `tools/modeling.py` beside the mate tools.
- Live tests on a two-block assembly (positions read back); docs, the
  skill, the pitfalls catalogue and the API coverage map.
