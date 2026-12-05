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

### D4. Creating the table

Settled by the probe (D4 is amended with the route that works): the table is
filled through `IDesignTable` if `InsertFamilyTableNew` gives an editable
table, else written to a temporary workbook through Excel and inserted with
`InsertFamilyTableOpen` (the temporary file is removed).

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

## Probe Findings (task 1.1, 2026-12-05, partial)

On this machine Excel's licence has expired, which blocks design tables:
1. `InsertFamilyTableNew` makes an empty table (row 1 "First Instance", no
   parameter columns, `Updatable` False); `IDesignTable.SetEntryText` then
   raises "This command is unavailable because the license to use this
   application has expired" (Microsoft Excel), and `UpdateModel` returns
   False: no configuration is made.
2. A workbook written through Excel (`DispatchEx`, saved as `.xls`) inserts
   with `InsertFamilyTableOpen` (True), but SOLIDWORKS reads only the title
   and two configuration names back: no parameter header, no values, no
   configurations.
3. `IDesignTable` rows start at 0 (`GetStartRowNumber`); the title sits in
   row 0 of an opened workbook.

The remaining questions (the working fill route, `UpdateModel` creating
configurations, delete behaviour) need a licensed Excel.
