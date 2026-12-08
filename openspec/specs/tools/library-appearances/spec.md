# tools/library-appearances Specification

## Purpose
Library appearances on a part, body or face, applied, listed and removed with read-back.

## Requirements

### Requirement: Library appearances are applied, listed and removed with read-back
The server SHALL register `find_appearances` (optional `search`),
`apply_appearance` (`appearance`, a library name or a `.p2m` path; `scope`
part, body or face, default part; `point_mm` for body and face),
`list_appearances` and `remove_appearance` (optional `appearance`; all
when omitted). Each appearance SHALL be reported with its `name`, `file`
and `targets` (`part`, a `body` by name or a `face` by area). An applied
appearance SHALL be read back on its target, and a removal SHALL be read
back with none of it left. An unknown or ambiguous name, a missing file,
a point on no face, an appearance the part does not carry and any
document but a part SHALL be refused.

#### Scenario: Brushed aluminium on the part, brass on a face
- **WHEN** "brushed aluminum" is applied to a block and "brushed brass" to
  its top face
- **THEN** `list_appearances` shows brushed aluminum on the part and
  brushed brass on a 1200 mm^2 face

#### Scenario: One appearance on two targets comes off whole
- **WHEN** brushed brass is on a face and a body and `remove_appearance`
  names it
- **THEN** neither target carries it

### Requirement: Every adapter layer exposes the appearance library tools
The base adapter interface, circuit breaker, connection pool, mock adapter
and real adapter SHALL each expose `find_appearances`, `apply_appearance`,
`list_appearances` and `remove_appearance`, the mock with the same names
and errors.

#### Scenario: Mock appearance
- **WHEN** the mock applies brushed aluminum to its part
- **THEN** `list_appearances` lists it on the part
