## ADDED Requirements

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
