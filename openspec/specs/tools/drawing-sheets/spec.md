# tools/drawing-sheets Specification

## Purpose
Lets an agent work with drawings of several sheets: list them, add one with
its paper size and scale, make one current, and delete one, each read back.

## Requirements
### Requirement: Drawing sheets are listed, added, activated and deleted
The server SHALL register `list_sheets`, `add_sheet` (`name`, `paper_size`,
`scale`, `projection`, each optional), `activate_sheet` (`name`) and
`delete_sheet` (`name`). `list_sheets` SHALL reply with every sheet in
order (its `name`, paper size, scale, projection and views) and the current
sheet. `add_sheet` SHALL make the new sheet current and read it back.
An unknown sheet, a name already used, a bad paper size or scale, and
deleting the only sheet SHALL be errors with the drawing unchanged.

#### Scenario: A second sheet
- **WHEN** a drawing with a front view on Sheet1 gets an A4 sheet at 1:2
- **THEN** `list_sheets` lists two sheets, the new one current, A4 at 1:2
  with no views, and Sheet1 with its one view

#### Scenario: Back to the first sheet and delete the second
- **WHEN** Sheet1 is activated and the second sheet deleted
- **THEN** one sheet is left, current, with its view

### Requirement: Every adapter layer exposes the sheet tools
The base adapter interface, circuit breaker, connection pool, mock adapter
and real adapter SHALL each expose `list_sheets`, `add_sheet`,
`activate_sheet` and `delete_sheet`, the mock with the same names and
errors.

#### Scenario: Mock sheets
- **WHEN** the mock adds a sheet to a new drawing
- **THEN** it lists Sheet1 and the new sheet, the new one current

### Requirement: Renaming and reordering sheets, general tables
The server SHALL register `rename_sheet` (`name`, `new_name`),
`reorder_sheets` (`order`: every sheet once) and `add_general_table`
(`rows` of equal length, `position_mm`), each read back. A name in use, an
order that misses or repeats a sheet, and ragged rows SHALL be errors.
Every adapter layer SHALL expose them.

#### Scenario: Sheets tidied and a table added
- **WHEN** Sheet2 is renamed Details and moved first, and a 3 x 2 table is
  added
- **THEN** the sheets read Details, Sheet1 and every cell reads back
