# tools/mate-editing Specification

## Purpose
Lets an agent see the mates of an assembly, change a distance or angle mate
or flip one, and delete a mate, each read back from the assembly.
Lengths are millimetres, angles degrees.

## Requirements
### Requirement: Mates are listed, edited and deleted
The server SHALL register `list_mates`, `edit_mate` (`name`, and at least
one of `distance_mm`, `angle_deg`, `flip`) and `delete_mate` (`name`).
`list_mates` SHALL reply with each mate's `name`, `type`, `alignment`,
`flipped`, the `components` it joins, its `distance_mm` or `angle_deg`, and
`suppressed`. `edit_mate` SHALL reply with the mate read back and the
components that moved. `delete_mate` SHALL reply with the mates left. An
unknown mate, a value for the wrong mate type, an edit with nothing to
change, and a value the assembly cannot satisfy SHALL be errors with the
assembly unchanged.

#### Scenario: A distance mate changed
- **WHEN** two blocks are held 15 mm apart by a distance mate and
  `edit_mate` sets 30 mm
- **THEN** `list_mates` reports 30 mm and the free block has moved 15 mm

#### Scenario: A mate deleted
- **WHEN** `delete_mate` deletes the distance mate
- **THEN** it is no longer listed and the other mates are

### Requirement: Every adapter layer exposes the mate tools
The base adapter interface, circuit breaker, connection pool, mock adapter
and real adapter SHALL each expose `list_mates`, `edit_mate` and
`delete_mate`, the mock with the same names and errors.

#### Scenario: Mock mates
- **WHEN** the mock adds a distance mate and lists the mates
- **THEN** the mate is listed with its distance
