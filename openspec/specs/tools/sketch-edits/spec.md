# tools/sketch-edits Specification

## Purpose
Lets an agent edit the open sketch: trim an entity back to its intersections
or to a corner with another, extend one to the next entity, and project a
face's or edges' outline into the sketch. Every reply reads the sketch back
with entity IDs that stay valid. Lengths are millimetres.

## Requirements
### Requirement: Entities are trimmed, extended and converted
The server SHALL register `sketch_trim` (`entity`, `point_mm`, `mode`
`closest` or `corner`, `other` for corner), `sketch_extend` (`entity`,
`point_mm`) and `sketch_convert_entities` (`face_point_mm` or
`edge_points_mm`). Each SHALL reply with every segment of the open sketch
(`id`, `kind`, `start_mm`, `end_mm`, `length_mm`) and the IDs `added` and
`removed`; segments the edit did not change SHALL keep their IDs. No open
sketch, an unknown entity ID, a point on nothing, or an edit that changes
nothing SHALL be an error with the sketch unchanged.

#### Scenario: Trimming a cross
- **WHEN** a horizontal line from (0, 0) to (60, 0) and a vertical one from
  (30, -20) to (30, 20) cross, and `sketch_trim` removes the horizontal
  line's piece at (45, 0)
- **THEN** the horizontal line runs from 0 to 30 (30 mm long) and the
  vertical one keeps its ID and its 40 mm

#### Scenario: A corner
- **WHEN** two lines stop short of each other and `sketch_trim` in `corner`
  mode joins them
- **THEN** both end at their intersection and the closed profile extrudes
  to the hand volume

#### Scenario: A face outline
- **WHEN** a sketch on the top face of a 60 x 40 x 10 mm block converts that
  face
- **THEN** four lines of 60, 40, 60 and 40 mm are added, and extruding them
  5 mm adds 12 000 mm3

### Requirement: Every adapter layer exposes the sketch edits
The base adapter interface, circuit breaker, connection pool, mock adapter
and real adapter SHALL each expose `sketch_trim`, `sketch_extend` and
`sketch_convert_entities`; the mock SHALL edit lines geometrically with the
same IDs and errors.

#### Scenario: Mock trim
- **WHEN** the mock trims the cross as above
- **THEN** the horizontal line reads 30 mm and the vertical keeps its ID
