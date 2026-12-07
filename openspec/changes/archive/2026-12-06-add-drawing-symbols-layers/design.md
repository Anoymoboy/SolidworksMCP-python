# Design

## Probe (2026-12-06, `spikes/drawings/probe_weld_datum_layers.py`)

- Weld: the plate's top edge picked; `InsertWeldSymbol3` returned an
  `IWeldSymbol`; `SetText(True, "5", "<AWLD-FILL>", "50", "", 0)` and
  `GetText` 1, 2, 3 read "5", "<AWLD-FILL>", "50" (`swWeldSymbolTextTypes_e`:
  1-3 above, 5-7 below). `GetWeldSymbolCount` 0 -> 1.
- `SetFieldWeld(True)` read back 1, which is `swFieldWeldNone`: the method
  takes the enum. With 2 it reads 2.
- Datum target: `InsertDatumTargetSymbol("A1", ...)` True,
  `GetDatumTargetSymCount` 0 -> 1.
- Layers: `AddLayer` 1, `GetLayer` read name, description, colour 255,
  visible; `Visible = False` and `SetCurrentLayer` took; `AddLayer` of the
  same name again also returned 1.

## Decisions

- ANSI symbol codes from `gtol.sym`, by name; `side` maps to top
  (other) and bottom (arrow), both writes each.
- Every text and both flags are read back and compared.
- Layer names are checked against `GetLayerList` before `AddLayer`.
