# Proposal

## Why

`get_mass_properties` measures a whole assembly. An agent checking weight
needs to know which component carries it, whether each part has the
material it should, and where each part's centre of mass sits, but no tool
measures one component of an assembly.

The SOLIDWORKS type library (2025, read 2026-12-05) has
`IModelDocExtension.CreateMassProperty2` returning an `IMassProperty2`
whose `SelectedItems` limits it to chosen components.

## What Changes

One new tool (294 → 295):

- **`get_component_mass_properties`**: each top-level component of the
  active assembly (or the ones named): mass, volume, density, material,
  centre of mass in assembly coordinates and its share of the assembly's
  mass, with the assembly's total.

Not in this change: bodies inside a component, components of
sub-assemblies one by one, and overriding a component's mass.

No breaking changes.

## Capabilities

### New Capabilities
- `tools/component-mass`: per-component mass properties of an assembly.

## Impact

- A new `adapters/solidworks/component_mass.py` mixin; every adapter layer
  and the mock; the tool in `tools/analysis.py`.
- A live test on a two-part assembly; docs, the skill, pitfalls and the API
  coverage map.
