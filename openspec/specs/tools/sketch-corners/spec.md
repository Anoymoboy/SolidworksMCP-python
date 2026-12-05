# tools/sketch-corners Specification

## Purpose
Lets an agent round or bevel the corner between two sketch entities and
split an open entity in two, each edit read back with entity IDs that stay
valid. Lengths are millimetres, angles degrees.

## Requirements
### Requirement: Sketch corners are filleted and chamfered, entities split
The server SHALL register `sketch_fillet` (`entity`, `other`,
`radius_mm`), `sketch_chamfer` (`entity`, `other`, `distance_mm`, and
`angle_deg` or `distance2_mm`) and `sketch_split` (`entity`, `point_mm`).
Each SHALL reply with the IDs it added and removed and every segment of the
sketch with its length, read back. An unknown entity, a bad size, a chamfer
with both an angle and a second distance, and an edit that changes nothing
SHALL be errors with the sketch unchanged.

#### Scenario: A rounded rectangle
- **WHEN** one corner of a 60 x 40 mm rectangle is filleted with radius 10
  and the profile is extruded 10 mm
- **THEN** the volume is 24000 - (100 - 25 pi) 10 = 23785.4 mm^3

#### Scenario: A bevelled corner
- **WHEN** one corner is chamfered 10 mm at 45 degrees and extruded 10 mm
- **THEN** the volume is 24000 - 500 = 23500 mm^3

#### Scenario: A chamfer by two distances
- **WHEN** the corner between the right line (`entity`) and the top line
  (`other`) is chamfered with `distance_mm` 20 and `distance2_mm` 10
- **THEN** the right line is 20 mm shorter, the top line 10 mm shorter, and
  the extruded volume is 23000 mm^3

#### Scenario: A split line
- **WHEN** a 60 mm line is split at its middle
- **THEN** the sketch has two 30 mm lines, the first keeping its ID

### Requirement: Every adapter layer exposes the corner edits
The base adapter interface, circuit breaker, connection pool, mock adapter
and real adapter SHALL each expose `sketch_fillet`, `sketch_chamfer` and
`sketch_split`, the mock with the same names and errors.

#### Scenario: Mock fillet
- **WHEN** the mock fillets two lines that meet with radius 5
- **THEN** each line is 5 mm shorter and an arc is added
