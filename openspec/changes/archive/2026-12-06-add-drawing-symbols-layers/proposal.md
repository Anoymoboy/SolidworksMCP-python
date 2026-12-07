# Proposal

## Why

Fabrication drawings need weld symbols, datum targets for parts located on
points or lines, and layers to group annotations. The drawing tools have
datum tags and geometric tolerances but none of these.

`IModelDoc2.InsertWeldSymbol3` / `IWeldSymbol`,
`IModelDoc2.InsertDatumTargetSymbol` and `IModelDoc2.GetLayerManager` /
`ILayerMgr` / `ILayer` (`sldworks.tlb`, 2025, read 2026-12-06).

## What Changes

New tools (333 → 337):
- **`add_weld_symbol`**: an ANSI weld symbol on an edge at a model point:
  type, size, length, arrow/other/both side, field weld, all around; read
  back.
- **`add_datum_target`**: a datum target (e.g. A1) on an edge; read back by
  the view's count.
- **`add_drawing_layer`** and **`list_drawing_layers`**: layers with a
  description, colour, visibility and the current layer; read back.

Not in this change: ISO/JIS weld symbol sets, contours and processes,
datum target areas, moving existing annotations between layers.

No breaking changes.

## Capabilities

### Modified Capabilities
- `tools/drawing-details`: weld symbols, datum targets and layers.

## Impact

- A new `adapters/solidworks/drawing_symbols.py` mixin (using the dimension
  tools' edge selection); every adapter layer and the mock; the tools in
  `tools/drawing.py`.
- A live test on a plate's front view; docs, the skill's drawing reference,
  pitfalls and the API coverage map.
