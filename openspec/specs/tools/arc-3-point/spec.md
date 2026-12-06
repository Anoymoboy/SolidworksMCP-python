# tools/arc-3-point Specification

## Purpose
Lets an agent draw an arc from points on it rather than its centre.

## Requirements
### Requirement: A 3-point arc is added to the open sketch
The server SHALL register `add_arc_3_point` (`start_mm`, `end_mm`,
`through_mm`). It SHALL add the arc from start to end through the third
point and reply with its id, centre, radius and length, the length read
back from the sketch. Points on one line, repeated points, bad points, no
open sketch and an arc whose read-back length differs SHALL be errors.

#### Scenario: A half disc
- **WHEN** an arc from (-20, 0) to (20, 0) through (0, 20) is closed with a
  line and extruded 10 mm
- **THEN** the arc reads radius 20 and 62.832 mm, and the solid is
  6283.2 mm3

### Requirement: Every adapter layer exposes add_arc_3_point
The base adapter interface, circuit breaker, connection pool, mock adapter
and real adapter SHALL each expose `add_arc_3_point`, the mock with the
same names and errors.

#### Scenario: Mock arc
- **WHEN** the mock adds the half circle
- **THEN** it reads radius 20
