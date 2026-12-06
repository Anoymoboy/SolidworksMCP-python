# Design

## Context

`drawing_dimensions.py` maps a model point onto a view and selects the edge
there (`_view_frame`, `_select_points`); `drawing_sheet.walk_annotations`
lists annotations by type (7 is surface finish).

## Probe Findings

Measured on SOLIDWORKS 2025, 2026-12-05
(`spikes/drawings/probe_surface_finish.py`), a 60 x 40 x 10 mm plate in a
1:1 front view:

- With the plate's top edge selected (model point 30, 40, 10),
  `IModelDocExtension.InsertSurfaceFinishSymbol3(1, 0, x, y, 0, 0, 0,
  "0.5", "", "Milled", "2.5", "3.2", "1.6", "")` returns the symbol, which
  lands in the view attached to the edge (`GetAttachedEntityTypes` (1,)).
- `ISFSymbol.GetSymbol()` returns the type (0 basic, 1 machining required);
  `GetText(i)` returns 1 the machining allowance, 2 the production method,
  3 the sampling length, 5 the maximum roughness, 6 the minimum roughness.
- With nothing selected the symbol is made unattached at the view's origin:
  the tool requires an edge.

## Decisions

### D1. Where the code goes

`adapters/solidworks/drawing_finish.py` (pure helpers: inputs, codes, the
read-back; the COM side using `_view_frame` and `_select_points`). The tool
joins `tools/drawing.py`.

### D2. Inputs

`view`, `edge_point_mm` (a model point on an edge), `roughness` (Ra, a
positive number in micrometres), `roughness_min`, `machining` (`required`,
`prohibited`, `any`; default `required`), `method`, `allowance`,
`sampling_length` (text).

### D3. The reply

The new symbol read back: `view`, `machining`, `roughness`,
`roughness_min`, `method`, `allowance`, `sampling_length`, `attached`, and
the view's `surface_finish_count`.

### D4. The mock

The mock records symbols per view and reads them back the same way.

## Risks / Trade-offs

None beyond the edge picking `add_dimension` already uses.

## Migration Plan

None: a new tool only.
