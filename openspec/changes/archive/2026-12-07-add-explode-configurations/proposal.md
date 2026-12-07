# Proposal

## Why

An assembly's exploded views belong to its configurations: each
configuration has its own, and one configuration can hold several (a full
explode and a partial one, say). The explode tools only knew one view, the
first, and the configuration tools refused assemblies, so an agent could
not make a second explode or one per configuration.

## What Changes

- **`add_exploded_view`** (new, 357 → 358): a new, empty exploded view in
  the active configuration, shown; later `add_explode_step` calls fill it.
- **`set_exploded`** gains an optional `view`: show or collapse that view,
  activating its configuration first when it belongs to another.
- The explode replies (`list_explode_steps` and the rest) carry
  `configuration`, the current `view`, `views` (this configuration's) and
  `views_by_configuration`.
- **`add_configuration`, `activate_configuration`, `delete_configuration`**
  now work on assemblies as well as parts.

Not in this change: deleting or renaming an exploded view (no API call),
dimension values and design tables per configuration in assemblies.

No breaking changes: new fields and an optional argument only.

## Capabilities

### Modified Capabilities
- `tools/exploded-views`: several views, per configuration.
- `tools/configurations-equations`: configurations of assemblies.

## Impact

- `adapters/solidworks/exploded_views.py`, `configurations.py`; every
  adapter layer and the mock; the tools in `tools/modeling.py` and
  `tools/configurations.py`.
- A live test; docs, the skill, pitfalls and the API coverage map.
