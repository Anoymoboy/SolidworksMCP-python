# Design

## Probe Findings

Measured on SOLIDWORKS 2025, 2026-12-06
(`spikes/annotations/probe_model_notes.py`), a 60 x 40 x 10 mm plate:

- `IModelDoc2.InsertNote(text)` with nothing selected makes a free note in
  the "Unassigned Items" annotation view; `IAnnotation.SetPosition(-0.02,
  0, 0)` places it at (-20, 0, 0) mm.
- With the top face selected first (`IEntity.Select4(False, null)` with a
  null `VT_DISPATCH`; `None` is a type mismatch), the note has one leader
  and `GetAttachedEntityTypes` (2,) (a face); `SetPosition(0.08, 0.05,
  0.02)` read back (80, 50, 10): an attached note stays in the face's
  plane.
- `IModelDocExtension.GetAnnotations()` lists both (type 6, `GetName`
  "DetailItem1", "DetailItem2"; `INote.GetText`).
- `IAnnotation.Select3(False, null)` did not select; `Select2(False, 0)`
  did, and `Extension.DeleteSelection2(0)` deleted the note.

## Decisions

### D1. Faces picked by a point

`face_point_mm` uses `part_features.resolve_faces`, as `list_faces` points
do; a point on no face is refused before anything is added.

### D2. Read back

The new note is found by name among the annotations after the insert; its
text must match and, with a face, it must be attached to a face.
