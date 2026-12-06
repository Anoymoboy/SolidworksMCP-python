# Proposal

## Why

A drawing's views are placed once when they are made. An agent cannot move
a view that lands on the title block, line a view up with another, or show
one view at a larger scale than the sheet, so a crowded sheet cannot be
tidied.

The SOLIDWORKS type library (2025, read 2026-12-05) has `IView.Position`,
`IView.AlignWithView`, `IView.RemoveAlignment`, `IView.GetAlignment`,
`IView.UseSheetScale` and `IView.ScaleRatio`.

## What Changes

Three new tools (291 → 294):

- **`move_drawing_view`**: put a view's centre at a sheet point; views
  projected from it move with it; `break_alignment` frees a projected view
  from its parent first. The reply lists every view's centre.
- **`align_drawing_view`**: line a view up horizontally or vertically with
  another, or remove its alignment (`none`).
- **`set_view_scale`**: a view's own scale (`"2:1"`, 0.5) or the sheet's
  (`"sheet"`).

Not in this change: rotating views, locking positions, and layouts chosen
automatically.

No breaking changes.

## Capabilities

### New Capabilities
- `tools/view-layout`: move, align and scale drawing views, read back.

## Impact

- A new `adapters/solidworks/drawing_layout.py` mixin; every adapter layer
  and the mock; the tools in `tools/drawing.py`.
- A live test on a plate drawing; docs, the skill's drawing reference,
  pitfalls and the API coverage map.
