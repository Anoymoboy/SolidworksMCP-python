# Design

## Context

`adapters/solidworks/configurations.py` adds, activates and deletes
configurations and reads a dimension in a configuration by activating it
(`GetSystemValue3` reads 0.0 for one that needs a rebuild). `tools/automation.py`
registers `manage_design_table` (planned). The project has no Excel library
(`openpyxl` is not installed).

What the type library does not say, and the probe must settle:
- how to create a table with given parameters and rows: `InsertFamilyTableNew`
  (an empty table, or one filled from the model?) then `Attach` /
  `SetEntryText` / `UpdateModel`; or write a workbook with Excel
  (`win32com.client.Dispatch("Excel.Application")`) and `InsertFamilyTableOpen`;
- the sheet's layout as `IDesignTable` reads it: which row holds the
  headers, where configuration names sit (column 0?), and whether
  `GetRowCount` / `GetColumnCount` count the header;
- whether `UpdateModel` creates a configuration for a new row
  (`AutoAddNewConfigs`), and deletes or keeps one whose row is removed;
- the units a cell holds (document units, mm) and how an invalid parameter
  name or a non-number is reported;
- whether `InsertFamilyTableNew` opens Excel in place and leaves an edit
  session to close (`CloseFamilyTable`), and what happens with no Excel;
- `DeleteDesignTable`: do the configurations stay with their values?

## Goals / Non-Goals

**Goals:**
- A family of configurations from one call, every value read back in its
  configuration.
- The table read back as SOLIDWORKS holds it, cells edited and rows added,
  the table removed with the configurations kept.

**Non-Goals:**
- Suppression and other non-dimension columns, assembly tables, linked
  external workbooks, sheet formatting.

## Decisions

### D1. Four tools, one module

`adapters/solidworks/design_tables.py` (pure helpers, then
`SolidWorksDesignTablesMixin`) and `tools/design_tables.py` with
`create_design_table`, `read_design_table`, `edit_design_table` and
`delete_design_table`, registered beside the configuration tools.
`manage_design_table` and `DesignTableInput` are removed (they never ran).

### D2. Inputs

`create_design_table`: `parameters` (dimension full names, checked against
the part's dimensions first, as `set_dimension` names them) and `rows`
(`[{"configuration": "Short", "values": [10, 40]}]`, one value per
parameter, mm). `edit_design_table`: `cells` (`{"Long": {"D1@Boss-Extrude1":
30}}`) and `add_rows` (as `rows`). Names match ignoring case. An unknown
parameter or configuration, a row with the wrong number of values, or a
duplicate configuration is refused before anything is written.

### D3. Read-back

Every reply carries the table as read (`parameters`, `rows` with each
configuration's cell texts) and, for create and edit, `values`: each
configuration's dimensions read by activating it and reading `SystemValue`
(the configuration active before is restored). A value that does not read
back as written is an error naming the configuration and parameter.

### D4. Creating and editing the table

Settled by the probe: `InsertFamilyTableNew`, then `EditTable2(False)` and
the cells written straight into `IDesignTable.Worksheet` (header row 2,
configurations from row 3), then `CloseFamilyTable` and a rebuild. Edits
open the table the same way and only change cells or append rows; rows are
never removed (SOLIDWORKS would block on a dialog). Delete selects the
`DesignTableFeature` and calls `DeleteSelection2(0)`.

### D5. The mock

The mock keeps one table per part (parameters, rows) and creates, updates
and deletes its configurations with the same names and errors, using the
per-configuration values of the configurations mock.

## Risks / Trade-offs

- **Excel.** Design tables need Excel; without it the tools fail with a
  message saying so. Excel opened for a table is closed again.
- **Rows removed in Excel by hand** may leave or delete configurations;
  `read_design_table` reports the table and `list_configurations` the
  configurations, so a mismatch is visible.

## Migration Plan

`manage_design_table` never ran; callers move to the four tools. Rollback is
reverting the change.

## Probe Findings (task 1.1, 2026-12-05)

First run, with Excel's licence expired: `SetEntryText` raised Excel's
licence error and nothing could be filled. Re-run the same day with Excel
licensed (`spikes/design_tables/probe_design_tables.py`), a 60 x 40 x 10 mm
block whose depth is `D1@Boss-Extrude1`:

1. **Filling cell by cell does not work.** After `InsertFamilyTableNew` and
   `CloseFamilyTable`, `IDesignTable.SetEntryText` no longer errors, but only
   one cell sticks, `Updatable` stays False and `UpdateModel` returns False:
   no configurations.
2. **A workbook inserted with `InsertFamilyTableOpen`** reads back only
   column A (title and configuration names): no header, no values, no
   configurations.
3. **Writing into the embedded worksheet works.** `InsertFamilyTableNew`,
   then `GetDesignTable().EditTable2(False)` opens the table for editing and
   `IDesignTable.Worksheet` is the Excel worksheet: A1 holds the title,
   row 2 the parameter names from column B, rows 3+ a configuration name in
   column A ("First Instance" in A3 is overwritten) and its values (mm) to
   the right. `CloseFamilyTable` then `EditRebuild3` makes a configuration
   per row: Short 10, Medium 20, Long 30 mm read back with volumes 24000,
   48000, 72000 mm^3 (hand values).
4. **Edit:** `EditTable2(False)` again, change cells and append rows the same
   way, `CloseFamilyTable`: Long 30 → 40 mm (96000 mm^3) and a new XL row at
   50 mm (120000 mm^3, a new configuration).
5. **Removing a row blocks:** SOLIDWORKS shows a modal "Delete
   Configurations?" dialog for configurations no longer in the table. The
   tools never remove rows.
6. **Read back:** `GetEntryText(row, col)` with row 0 the header (parameter
   names from column 1) and rows 1+ the configurations; `GetEntryValue`
   gives numbers. `GetHeaderText` returns garbage: not used.
7. **Delete:** `DeleteDesignTable()` does nothing. Selecting the
   `DesignTableFeature` (under the `Tables` folder) and
   `IModelDocExtension.DeleteSelection2(0)` deletes it; the configurations
   stay with their values. `GetDesignTable()` still returns a stale object
   afterwards (`Attach` False, `GetRowCount` -2), so the table's existence
   is judged by the feature tree.
