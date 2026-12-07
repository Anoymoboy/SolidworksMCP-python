# Design

## Probe (2026-12-06, `spikes/drawings/probe_table_sheets_scale.py`, `probe_tss_module.py`)

- `InsertScale(1, True, 2, 2, 2)` on a 6 000 mm^3 box: 48 000; `(1,
  False, 1, 2, 3)`: 36 000.
- `Sheet("Sheet2").SetName("Details")` renamed it; `ReorderSheets(["Details",
  "Sheet1"])` returned False with a list and worked with a typed string
  array.
- `InsertGeneralTableAnnotation(True, 0.05, 0.25, 1, "", 3, 2)`: a 3 x 2
  table; `Text(row, col)` put and read through `Invoke`.

## Decisions

- The scale is judged by the volume: after / before must be the product of
  the factors (1e-4), as the other part features are judged by their
  change.
- `reorder_sheets` needs every sheet named once.
- Table rows must be the same length; empty cells are left blank.
