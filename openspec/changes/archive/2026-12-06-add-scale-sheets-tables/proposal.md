# Proposal

## Why

Three small gaps in the coverage map:
- Parts are scaled for shrink allowance, wrong units or prototypes, and
  nothing does that.
- A drawing's sheets can be added, activated and deleted, but not renamed
  or put in order.
- There is no general table for hand-written lists (cut lists, hole
  schedules, notes).

## What Changes

New tools (342 → 346):
- **`scale_body`**: scale a part by one factor or per axis, about the
  origin or centroid; checked by the volume ratio.
- **`rename_sheet`** and **`reorder_sheets`**: read back from the sheet
  list.
- **`add_general_table`**: a table from given cell texts, every cell read
  back.

No breaking changes.

## Capabilities

### Modified Capabilities
- `tools/part-features`: scaling.
- `tools/drawing-sheets`: renaming, reordering and general tables.

## Impact

- New `body_scale.py` and `drawing_tables.py` mixins; `drawing_sheet.py`
  gains rename and reorder; every adapter layer and the mock; the tools in
  `tools/part_features.py` and `tools/drawing.py`.
- A live test; docs, the skill's drawing reference, pitfalls and the API
  coverage map.
