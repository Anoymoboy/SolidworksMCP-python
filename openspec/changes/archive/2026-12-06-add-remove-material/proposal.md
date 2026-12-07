# Proposal

## Why

`set_material` puts a material on a part, but nothing took one off: an agent
that assigned the wrong one, or needs a part without one, had no way back.

## What Changes

One new tool (354 → 355):

- **`remove_material`**: take the material off the active part (all
  configurations, or one), read back; the reply names the material it had.

No breaking changes.

## Capabilities

### New Capabilities
- `tools/remove-material`: remove a part's material.

## Impact

- `remove_material` on the documentation mixin beside `set_material`;
  every adapter layer and the mock; the tool in `tools/engineering_data.py`.
- A live test on a steel block; docs, the skill, pitfalls and the API
  coverage map.
