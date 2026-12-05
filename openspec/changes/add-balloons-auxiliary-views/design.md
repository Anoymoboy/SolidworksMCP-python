# Design

## Context

`drawing_views.py` places section, detail and projected views from model
points and reads every view back (`VIEW_TYPES` already names type 5
`auxiliary`). `drawing_dimensions.py` picks a view's edge by a model point
(`nearest_edge`: `GetVisibleEntities2` and `GetClosestPointOn`, then
`IView.SelectEntity`). `drawing_sheet.py` walks annotations by type.

What the probe must settle:
- `CreateAuxiliaryViewAt2` with the edge selected through
  `IView.SelectEntity`: the view made, its type and parent, where the point
  puts it, and what `Flip` and `NotAligned` do;
- `CreateAutoBalloonOptions` / `AutoBalloon5` under late binding (setting
  the options' properties), with the view selected; what it returns, and how
  balloons read back (annotation type, `INote.IsBomBalloon`, the text: item
  numbers), with and without a BOM table;
- balloons on a part view (one balloon, or none).

## Goals / Non-Goals

**Goals:** auto balloons on an assembly view read back with item numbers;
auxiliary views from an edge read back like the other views.
**Non-Goals:** single or stacked balloons, balloon styling, auxiliary views
from a sketch line.

## Decisions

### D1. Where the code goes

`create_auxiliary_view` joins `SolidWorksDrawingViewsMixin` (it places a
view, reuses `place` and the view read-back) and picks the edge with
`drawing_dimensions.nearest_edge`. `add_balloons` goes in a new
`drawing_balloons.py` mixin. Tools in `tools/drawing.py`.

### D2. Balloon read-back

Before and after `AutoBalloon5`, the view's notes that are balloons are
listed (text = item number); the reply gives the balloons added (`item`,
`component` when the balloon's attached entity names one) and their count.
No balloon added is an error.

### D3. Auxiliary view input

`view`, `edge_point_mm` (a model point on a straight edge the view shows),
optional `label`, `flip`, `position_mm`. Placement as for projected views,
on the side the probe shows the view goes.

### D4. The mock

The mock balloons each component of an assembly view (or one for a part
view) with item numbers 1..n, and makes an auxiliary view of a canned size.

## Risks / Trade-offs

- Balloon placement may overlap views; `analyze_drawing_annotations` and
  the sheet show it, and `arrange_dimensions` does not move balloons.

## Migration Plan

Additive. Rollback is reverting the change.

## Probe Findings (task 1.1, 2026-12-05)

1. **Auxiliary:** with the front view active and the 45 degree edge picked
   through the view (`nearest_edge`, 0.0 mm, then `IView.SelectEntity`),
   `CreateAuxiliaryViewAt2(x, y, 0, False, "A", True, False)` makes a view
   of type 5 (`auxiliary`) whose parent is the front view. Aligned, it is
   snapped onto the edge's normal through the parent (asked for (194.3,
   214.3), placed at (189.3, 219.3)), so the default position is along that
   normal, away from the parent, clear of its box.
2. **Balloons:** `CreateAutoBalloonOptions` gives options (`Layout` 1 square,
   2 circle, 3 top, 4 bottom, 5 right, 6 left; `IgnoreMultiple` True by
   default); with the view active and selected (`SelectByID2` with a null
   callout), `AutoBalloon5(options)` returns the balloon notes (a tuple). The
   view's notes then read "1" and "2" with `INote.IsBomBalloon()` True. No
   BOM table is needed. The attached entity is an edge, so a balloon's
   component is not reported (the spec's `component` is dropped).
