# Proposal

## Why

`set_appearance` gives a part, body or face a plain colour. The look a
designer picks in SOLIDWORKS is usually a library appearance (brushed
aluminium, polished brass, wood, rubber), a `.p2m` file with its texture
and finish, and an agent could neither apply one nor see which ones a part
carries.

## What Changes

Four new tools (363 → 367), beside `set_appearance`:

- **`find_appearances`**: search the installed appearance library by name
  or folder.
- **`apply_appearance`**: put a library appearance (by name or `.p2m`
  path) on the active part, the body through a point or the face through a
  point; read back.
- **`list_appearances`**: the appearances the part carries, each with its
  targets (the part, bodies by name, faces by area).
- **`remove_appearance`**: take one appearance (every target) or all of
  them off; read back.

Not in this change: decals, texture mapping (scale, angle), assemblies,
display-state-specific appearances.

No breaking changes.

## Capabilities

### New Capabilities
- `tools/library-appearances`: library appearances on a part, body or
  face, applied, listed and removed with read-back.

## Impact

- A new `adapters/solidworks/library_appearances.py` mixin; every adapter
  layer and the mock; the tools in `tools/engineering_data.py`.
- A live test; docs, the skill, pitfalls and the API coverage map.
