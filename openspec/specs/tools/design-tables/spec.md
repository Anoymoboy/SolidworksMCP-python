# tools/design-tables Specification

## Purpose
Lets an agent drive a family of part configurations from one design table:
create it from dimension names and rows of values, read it, edit cells and
add rows, and delete it while keeping the configurations. Every value is
read back in its configuration. Lengths are millimetres.

## Requirements
### Requirement: A design table is created from parameters and rows
The server SHALL register `create_design_table` (`parameters`: dimension full
names; `rows`: each a `configuration` and one value per parameter, mm). It
SHALL make a configuration for each row and reply with the table as
SOLIDWORKS reads it and each configuration's values read back. An unknown
dimension name, a row with the wrong number of values, a duplicate
configuration name, a part that already has a design table, or a machine
without Excel SHALL be an error with nothing changed.

#### Scenario: Three lengths of a plate
- **WHEN** a 60 x 40 x 10 mm block gets a design table on
  `D1@Boss-Extrude1` with rows `Short` 10, `Medium` 20 and `Long` 30
- **THEN** the part has those three configurations, each reads its depth
  back, and their volumes are 24 000, 48 000 and 72 000 mm3 within 0.1 %

#### Scenario: An unknown dimension
- **WHEN** `parameters` names `D9@Nothing`
- **THEN** the response has `status: "error"` naming it, and the part has no
  design table

### Requirement: A design table is read, edited and deleted
The server SHALL register `read_design_table` (read-only: `parameters`,
`rows`, `linked`), `edit_design_table` (`cells`: values by configuration and
parameter; `add_rows`: new configurations) and `delete_design_table`. An edit
SHALL update the model and read each changed value back in its
configuration. Deleting SHALL remove the table and keep the configurations
with their values. An unknown configuration or parameter in `cells` SHALL be
an error with nothing changed.

#### Scenario: Lengthening one variant
- **WHEN** `edit_design_table` sets `Long` to 40 and adds a row `XL` 50
- **THEN** `Long` reads 40 mm (96 000 mm3), `XL` exists and reads 50 mm

#### Scenario: Deleting the table
- **WHEN** `delete_design_table` runs
- **THEN** `read_design_table` reports no table and every configuration
  still reads its value

### Requirement: Every adapter layer exposes design tables
The base adapter interface, circuit breaker, connection pool, mock adapter
and real adapter SHALL each expose `create_design_table`,
`read_design_table`, `edit_design_table` and `delete_design_table`. The mock
SHALL keep a table per part and create and update its configurations with
the same names and errors. `manage_design_table` SHALL no longer be
registered.

#### Scenario: Mock table
- **WHEN** the mock creates a table with rows `A` 10 and `B` 20
- **THEN** `list_configurations` includes `A` and `B`, and
  `get_dimension` with `configuration` `B` reads 20
