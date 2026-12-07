# Proposal

## Why

Long parts (shafts, rails, frames) do not fit a sheet at a readable scale
without a break; a drawing often shows only part of a view (a crop); and
shafts and holes seen side-on need centerlines. None of the drawing tools
does any of these.

`IView.InsertBreak3`, `IDrawingDoc.BreakView`, `IView.Crop2` and
`IDrawingDoc.InsertCenterLine2` (`sldworks.tlb`, 2025, read 2026-12-06).

## What Changes

New tools (330 → 333):
- **`create_break_view`**: break lines between two model points, the view
  broken; read back by `IsBroken` and how much the view shortened.
- **`crop_view`**: crop a view to a circle around a model point; read back
  by `IsCropped`.
- **`add_centerlines`**: centerlines for a view's shafts and holes seen
  side-on; read back by the view's centerline count.

Not in this change: broken-out sections, crop profiles other than circles,
centerlines between chosen edges.

No breaking changes.

## Capabilities

### Modified Capabilities
- `tools/drawing-details`: break views, cropped views and centerlines.

## Impact

- A new `adapters/solidworks/drawing_breaks.py` mixin; every adapter layer
  and the mock; the tools in `tools/drawing.py`.
- A live test (a bar broken and cropped at 1:2, a shaft's centerline);
  docs, the skill's drawing reference, pitfalls and the API coverage map.
