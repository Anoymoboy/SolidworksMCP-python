# Proposal

## Why

`export_image` turns the model to a named view and zooms to fit, but only
for the picture: an agent could not set the view on screen (to look at the
model, or before `print_document` or a section cut), choose how it is drawn
(wireframe, hidden lines, shaded), or read what the view is.

## What Changes

Two new tools (358 → 360), beside `export_image`:

- **`set_view`**: turn the active part or assembly to a standard view,
  zoom to fit, and set the display mode; read back.
- **`get_view`**: read the orientation, the direction toward the viewer,
  the zoom scale and the display mode.

Not in this change: custom view angles, named user views, perspective.

No breaking changes.

## Capabilities

### New Capabilities
- `tools/model-view`: the on-screen view of a part or assembly, set and
  read back.

## Impact

- A new `adapters/solidworks/model_view.py` mixin; every adapter layer and
  the mock; the tools in `tools/export.py`.
- A live test; docs, the skill, pitfalls and the API coverage map.
