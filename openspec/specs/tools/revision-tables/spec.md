# tools/revision-tables Specification

## Purpose
Lets an agent keep a drawing's revision history: add revisions to the
revision table and read it back, with the current revision.

## Requirements
### Requirement: Revisions are added and listed
The server SHALL register `add_revision` (`description`, and optional
`revision`, `date`, `approved`) and `list_revisions`. `add_revision` SHALL
make the current sheet's revision table when there is none, add a row, and
reply with every row read back (by its column titles), the `current`
revision and `count`. `list_revisions` SHALL reply the same way, with no
rows when the sheet has no table. A blank description, a bad date and a
revision already in the table SHALL be errors with the drawing unchanged.

#### Scenario: Two revisions
- **WHEN** a new drawing gets revision A "Initial release" and then a
  revision with no letter given, "Hole moved"
- **THEN** the table has two rows, A and B, with their descriptions and
  dates, and the current revision is B

### Requirement: Every adapter layer exposes the revision tools
The base adapter interface, circuit breaker, connection pool, mock adapter
and real adapter SHALL each expose `add_revision` and `list_revisions`, the
mock with the same names and errors.

#### Scenario: Mock revisions
- **WHEN** the mock adds two revisions with no letters
- **THEN** they are A and B, and B is current
