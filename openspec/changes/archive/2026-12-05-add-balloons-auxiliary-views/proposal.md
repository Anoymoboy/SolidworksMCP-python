# Proposal

## Why

`add-drawing-details` left two gaps a normal detail drawing hits:

- **Balloons.** An assembly drawing gets a BOM table (`insert_bom_table`)
  but no balloons tying its rows to the parts; `add_annotation` (planned)
  names balloons but never ran.
- **Auxiliary views.** A face at an angle is shown foreshortened in every
  model and projected view; the auxiliary view, square to an edge, shows it
  at true size and is missing.

The SOLIDWORKS type library (2025, read 2026-12-05) has
`IDrawingDoc.AutoBalloon5(IAutoBalloonOptions)` (options from
`CreateAutoBalloonOptions`: layout, style, size, item numbering, ignore
multiple instances) and `IDrawingDoc.CreateAuxiliaryViewAt2(X, Y, Z,
NotAligned, Label, ShowArrow, Flip)` with an edge of the parent selected.

## What Changes

Two new tools (262 → 264):

- **`add_balloons`**: balloons every component of an assembly view
  (`layout`: square, circular, top, bottom, left or right; `ignore_multiple`
  instances), each read back with its item number and the component it
  points at.
- **`create_auxiliary_view`**: a view square to an edge of a parent view,
  picked by a model point on the edge (as `add_dimension` picks edges),
  placed beside the parent unless `position_mm` is given; read back like
  the other views (type `auxiliary`).

`analyze_drawing_annotations` lists the balloons, and
`validate_drawing_completeness` checks an auxiliary view for dimensions like
a projected one.

Not in this change: single balloons on a chosen component, stacked
balloons, balloon styles beyond the layout, and auxiliary views from a
sketch line.

## Capabilities

### New Capabilities
- `tools/drawing-balloons-auxiliary`: auto balloons on an assembly view and
  auxiliary views from an edge.

### Modified Capabilities
- `agents/usage-skill`: the drawing workflow names the two tools.

## Impact

- **Touches COM/adapter code.** New adapter methods on the base interface,
  the circuit-breaker and connection-pool wrappers, the mock adapter and the
  drawing mixins (`drawing_views.py` for the auxiliary view, a new
  `drawing_balloons.py`). All COM calls stay on the connect thread.
- Tools: `tools/drawing.py`; levels, hints, classifier rules; the
  completeness check treats auxiliary views like projected ones.
- Docs: the drawing catalog, tool counts, API coverage, pitfalls, the skill's
  drawing reference.
- Tests: unit tests at 100 % coverage; live tests on an assembly drawing and
  a part with an angled face.
