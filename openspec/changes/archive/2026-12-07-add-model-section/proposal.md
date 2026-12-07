# Proposal

## Why

A picture of the outside of a part does not show its inside: a pocket, a
wall thickness, an internal channel. SOLIDWORKS cuts the view with a plane
(View > Display > Section View) without changing the model, but no tool
could, so `export_image` could only show the outside.

## What Changes

Two new tools (355 → 357):

- **`set_model_section`**: cut the active part or assembly on screen with a
  named plane at an offset, optionally keeping the other side; read back.
- **`clear_model_section`**: take the cut off.

Not in this change: second and third cutting planes, section colours.

No breaking changes.

## Capabilities

### New Capabilities
- `tools/model-section`: an on-screen section cut, shown and taken off.

## Impact

- A new `adapters/solidworks/model_section.py` mixin; every adapter layer
  and the mock; the tools in `tools/export.py`.
- A live test with pictures; docs, the skill, pitfalls and the API coverage
  map.
