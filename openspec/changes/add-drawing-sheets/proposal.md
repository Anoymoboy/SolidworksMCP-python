# Proposal

## Why

The drawing tools work on one sheet: `update_sheet_format` changes the
current sheet and every view goes on it. A drawing of an assembly and its
parts, or a part with many views, needs more sheets, and an agent cannot add
one, move between them, see them, or remove one.

The SOLIDWORKS type library (2025, read 2026-12-05) has
`IDrawingDoc.NewSheet4` (name, paper size, format, scale, projection, format
file, size), `GetSheetNames`, `ActivateSheet(name)`, `GetCurrentSheet`, and
sheet deletion through selection.

## What Changes

Four new tools (273 → 277):

- **`list_sheets`**: every sheet in order with its paper size, scale,
  projection, format and views, and which one is current.
- **`add_sheet`**: a new sheet (`name` optional; paper size, scale and
  projection as `update_sheet_format` takes them, the current sheet's by
  default), made current; read back.
- **`activate_sheet`**: make a sheet current by name, so the view and
  annotation tools work on it.
- **`delete_sheet`**: delete a sheet and its views by name; the last sheet
  can't be deleted.

Also: the usage skill's drawing reference and the drawing catalog cover
them; support levels, hints and the error classifier know them.

Not in this change: renaming or reordering sheets, copying a sheet, and
moving views between sheets.

No breaking changes: existing tools are unchanged.

## Capabilities

### New Capabilities
- `tools/drawing-sheets`: list, add, activate and delete drawing sheets,
  each read back.

### Modified Capabilities
- `agents/usage-skill`: the skill names the sheet tools.

## Impact

- `adapters/solidworks/drawing_sheet.py` gains the four operations; every
  adapter layer and the mock; tools in `tools/drawing.py`.
- Live tests on a two-sheet drawing; docs, the skill, the pitfalls
  catalogue and the API coverage map.
