# Proposal

## Why

Configurations and per-configuration dimensions are built
(`add-configurations-equations`), but a family of variants is still one call
per configuration and per value. Designers keep such families in a design
table: an Excel sheet inside the part, one row per configuration and one
column per dimension. `manage_design_table` is registered but planned only
(no adapter implements it), and its catch-all input (an `operation`, an
`excel_file`, aliases) is hard for an agent to use well.

The SOLIDWORKS type library (2025, read 2026-12-05) has the calls:
- `IModelDoc2.InsertFamilyTableNew()`, `InsertFamilyTableOpen(FileName)`,
  `InsertFamilyTableEdit()`, `CloseFamilyTable()`, `GetDesignTable()` and
  `DeleteDesignTable()`;
- `IDesignTable`: `Attach`, `Detach`, `GetRowCount`, `GetColumnCount`,
  `GetHeaderText(col)`, `GetEntryText(row, col)`, `SetEntryText(row, col,
  text)`, `AddRow`, `UpdateTable`, `UpdateModel`, `Updatable`, `FileName`,
  `LinkToFile`, `AutoAddNewConfigs`, `SaveAsExcelFile`.

A design table needs Microsoft Excel on the machine; the tools say so when it
is missing.

## What Changes

`manage_design_table` is replaced by four focused tools (259 → 262):

- **`create_design_table`**: a table on the active part from `parameters`
  (dimension full names such as `D1@Boss-Extrude1`) and `rows` (a
  configuration name and a value in mm for each parameter). SOLIDWORKS makes
  a configuration per row; the reply reads every configuration's values back.
- **`read_design_table`** (read-only): the table's parameters and rows as
  SOLIDWORKS holds them, and whether it is linked to a file.
- **`edit_design_table`**: change cells (`{configuration: {parameter:
  value}}`) and add rows (new configurations); the model updates and each
  changed value is read back in its configuration.
- **`delete_design_table`**: remove the table; the configurations and their
  values stay.

Each value is read back by activating its configuration (as
`get_dimension` with `configuration` does), and live tests check volumes.

Not in this change: suppression states (`$STATE@Feature`) and other
non-dimension columns (`$COLOR`, custom properties), tables in assemblies,
linking to an external workbook, and editing the sheet's formatting.

Breaking: `manage_design_table` is removed. It never ran (every call
returned `not_supported`), so no caller can depend on its results.

## Capabilities

### New Capabilities
- `tools/design-tables`: creating, reading, editing and deleting a part's
  design table, with configurations driven from its rows.

### Modified Capabilities
- `agents/usage-skill`: the variants workflow adds design tables for families
  of configurations.

## Impact

- **Touches COM/adapter code.** New adapter methods on the base interface,
  the circuit-breaker and connection-pool wrappers, the mock adapter and a
  new mixin (`adapters/solidworks/design_tables.py`). All COM calls stay on
  the connect thread through `_handle_com_operation`; Excel, when driven, is
  driven the same way.
- Tools: a new `tools/design_tables.py`; `manage_design_table` and its input
  leave `tools/automation.py`; `tool_hints.py`, `support_levels.py`,
  `error_classifier.py`.
- Docs: the catalog (configurations page), tool counts, API coverage, the
  pitfalls and the usage skill.
- Tests: unit tests on the mock and fake COM at 100 % coverage; live tests
  that read every configuration's values and volumes back.
