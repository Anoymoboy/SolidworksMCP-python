# Design

## Context

`drawing_views.py` finds and reads views (outline, scale, centre); every
drawing tool runs through its `_drawing_op` guard.

## Probe Findings

Measured on SOLIDWORKS 2025, 2026-12-05
(`spikes/drawings/probe_view_layout.py`), a 60 x 40 x 10 mm plate at 1:1, a
front view at (120, 150) mm and projected views right and below:

- `IView.Position` written as a plain tuple through late binding lands
  shifted ((0.100, 0.160) became (0, 0.100)); written as a typed
  `VT_ARRAY | VT_R8` through `Invoke(DISPATCH_PROPERTYPUT)` it is exact.
  `ScaleRatio` is the same.
- `GetAlignment()` is 1 on a parent with projections, 2 on a projected
  view, 0 on a free one. Moving the parent carries its projections; moving
  a projected view only moves it along its free axis.
  `RemoveAlignment()` frees it.
- `AlignWithView(1, base)` aligns horizontally (same y), `(3, base)`
  vertically (same x); 2 and 4 also aligned horizontally, 5 put the view
  off to one side; `AlignHorizontalTo(name)` did nothing.
- `UseSheetScale = False` then `ScaleRatio = (2, 1)` gives 2:1;
  `UseSheetScale = True` returns to the sheet scale.

## Decisions

### D1. Centres, not origins

The tools speak in view centres (the outline's middle), as every other
drawing tool reports `position_mm`; the move shifts `Position` by the
difference.

### D2. Alignment is reported, not fought

A projected view kept on its axis is not an error: the reply's
`held_by_alignment` names the axis and the message says how to free it. A
free view that does not reach the point is an error.

### D3. Read back

Every reply reads the view again (centre, scale, alignment); align checks
the centres are lined up, scale checks the ratio.
