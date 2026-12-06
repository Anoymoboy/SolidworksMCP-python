# Proposal

## Why

Model-based definition puts notes on the 3D model itself: "MACHINE THIS
FACE" with a leader, a part number, a process note. The drawing tools add
notes to sheets, but nothing adds, lists or removes a note on a part or
assembly.

The SOLIDWORKS type library (2025, read 2026-12-06) has
`IModelDoc2.InsertNote`, `IModelDocExtension.GetAnnotations` and
`IAnnotation.SetPosition`, `Select2` and `DeleteSelection2`.

## What Changes

Three new tools (299 → 302):

- **`add_model_note`**: a note on the active part or assembly at a model
  point, with a leader to the face through `face_point_mm` when given.
- **`list_model_annotations`**: the model's annotations (name, type, text,
  position, what they are attached to, leaders).
- **`delete_model_annotation`**: delete one by name.

Not in this change: 3D dimensions and GD&T on the model, annotation views,
and editing a note's text.

No breaking changes.

## Capabilities

### New Capabilities
- `tools/model-notes`: notes on the 3D model, listed and deleted.

## Impact

- A new `adapters/solidworks/model_notes.py` mixin; every adapter layer and
  the mock; the tools in `tools/engineering_data.py`.
- A live test on a plate; docs, pitfalls and the API coverage map.
