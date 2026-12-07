# Design

## Probes (2026-12-06, `spikes/drawings/`)

- `InsertBreak3` with orientation 0 or style 0: None (the enums start at 1).
  With orientation 2 and style 2: None for absolute sheet metres and for
  model metres; -0.05 and 0.05 (model x 50 and 150 on a 200 mm bar at 1:1,
  measured from the view's centre) worked. `BreakView` with the view
  selected: outline 208.6 -> 118.6 mm, `IsBroken` True.
- At 1:2 the same -0.05/0.05 took the whole bar out (90 mm shorter): the
  positions are sheet metres from the view's centre, not model lengths.
  Converting model points to the sheet gave 40 mm shorter (100 mm of model,
  50 of sheet, less 10).
- Crop: a sketched circle selected, `Crop2` returned 1, `IsCropped` True;
  the outline and `GetVisibleEntityCount2` did not change.
- `InsertCenterLine2` with the shaft's view selected: count 0 -> 1. With a
  bar seen face-on: none.

## Decisions

- Break points as model points, converted through the view's transform; the
  points must be apart along the break.
- `crop_view` deletes its circle if the crop fails, and refuses a view
  already cropped.
- `add_centerlines` refuses when SOLIDWORKS adds none, pointing to
  `auto_center_marks` for end-on holes.
