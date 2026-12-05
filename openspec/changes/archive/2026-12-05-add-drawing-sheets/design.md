# Design

## Context

`drawing_sheet.py` reads the current sheet (`GetCurrentSheet`,
`GetProperties2`, `GetTemplateName`) and sets it up (`SetupSheet5`) from a
checked request (`sheet_request`). Views are found per drawing through
`io._view_names`.

What the probe must settle:
- `NewSheet4` with a standard paper and its format: the sheet made, whether
  it becomes current, and the name when none is given;
- `GetSheetNames` order, `ActivateSheet`, and reading each sheet's
  properties (`GetSheets` / `Sheet(name)`);
- the views on each sheet (`GetViews` per sheet, or `ISheet.GetViews`), and
  whether the view tools see only the current sheet's views;
- deleting a sheet: `SelectByID2(name, "SHEET", ...)` and `EditDelete`;
  what happens to the last sheet.

## Probe Findings

Measured on SOLIDWORKS 2025, 2026-12-05 (`spikes/drawings/probe_sheets.py`):

- **Add:** `NewSheet4(name, paper, paper, s1, s2, first_angle, "", 0, 0,
  "Default", 0, 0, 0, 0, 0, 0)` returns True, loads the standard format
  for the paper (A4: `a4 - landscape.slddrt`) and makes the new sheet
  current; the next `create_drawing_view` lands on it. With no name the
  sheet is called `Sheet<n>` (n counts sheets ever made, e.g. `Sheet3`). A
  name already used returns False and adds nothing.
- **List:** `GetSheetNames()` in tree order; `Sheet(name)` gives `ISheet`
  (`GetProperties2`, `GetTemplateName`, `GetViews` for its views,
  `IView.GetName2`). The current sheet is `GetCurrentSheet().GetName()`.
  `GetViews()` on the drawing returns every sheet's views, so the view
  tools see all sheets.
- **Activate:** `ActivateSheet(name)` returns True, or False for an unknown
  sheet.
- **Delete:** `SelectByID2(name, "SHEET", ...)` selects the sheet, but
  `EditDelete` deletes nothing; `IModelDocExtension.DeleteSelection2(0)`
  deletes it with its views. Deleting the only sheet also "works":
  SOLIDWORKS makes a new empty `Sheet<n>` in its place, so the tool refuses
  it.

## Goals / Non-Goals

**Goals:** sheets listed, added, made current and deleted, each read back.
**Non-Goals:** renaming, reordering, copying sheets; moving views.

## Decisions

### D1. Where the code goes

The four operations join `SolidWorksDrawingSheetMixin`, reusing
`sheet_request` (paper, scale, projection) and `describe_sheet`. Tools join
`tools/drawing.py` beside `update_sheet_format`.

### D2. Inputs

- `list_sheets`: none.
- `add_sheet`: `name` (optional), `paper_size`, `scale`, `projection`
  (each optional; the current sheet's when left out).
- `activate_sheet`, `delete_sheet`: `name`.

### D3. The reply

`list_sheets`: `sheets` (each `name`, `current`, the sheet description and
`views`) and `current`. The others: the sheet acted on and the sheets after.

### D4. The mock

The mock keeps a list of sheets (one, "Sheet1", on a new drawing) with their
descriptions and the current one; views stay where they were made.

## Risks / Trade-offs

- A name already used is refused before SOLIDWORKS is called.

## Migration Plan

None: new tools only.
