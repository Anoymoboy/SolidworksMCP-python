# Proposal

## Why

A family of parts often keeps a child configuration under its parent, and a
model is shown several ways (painted, a part hidden) without new geometry.
`add_configuration` only made independent copies, nothing touched display
states, and exploding an assembly meant choosing every step by hand.

`IConfigurationManager.AddConfiguration2` (its `ParentConfigName`),
`IConfiguration` display-state methods and `IAssemblyDoc.AutoExplode`
(`sldworks.tlb`, 2025, read 2026-12-06).

## What Changes

- **`add_configuration`**: new `derived` (a child of the configuration
  copied) and `comment` options; the reply reads `parent` and `comment`
  back.
- **`list_display_states`**, **`add_display_state`**,
  **`rename_display_state`**, **`apply_display_state`** (new): the active
  configuration's display states in a part or an assembly, each read back.
- **`auto_explode`** (new): an automatic exploded view, the move read from
  the components.
- Tools 346 → 351.

Not in this change: changing what a display state shows (appearance and
visibility are set with the existing tools), deleting display states, and
explode states per configuration.

No breaking changes: the new options default to the old behaviour.

## Capabilities

### Modified Capabilities
- `tools/configurations-equations`: derived configurations, comments and
  display states.
- `tools/exploded-views`: auto-explode.

## Impact

- `adapters/solidworks/configurations.py` (parent and comment), a new
  `display_states.py` mixin, `exploded_views.py` (`auto_explode`); every
  adapter layer and the mock; the tools in `tools/configurations.py` and
  `tools/modeling.py`.
- A live test; docs, pitfalls and the API coverage map.
