# tools/cut-features Specification

## Purpose
Lets an agent cut material from a part by revolving, sweeping or lofting
sketches, each cut checked by the volume it removes.

## Requirements
### Requirement: Revolved, swept and lofted cuts
The server SHALL register `create_cut_revolve` (`angle_deg`, `sketch`,
`both_directions`, `reverse`), `create_cut_sweep` (`path`, and `profile` or
`circular_diameter_mm`) and `create_cut_loft` (`profiles`, two or more).
Each SHALL reply with the cut's `name`, its inputs and the volume and body
count before and after. A cut that removes no material SHALL be deleted and
reported as an error; an unknown sketch, an angle outside 0-360 degrees, a
sweep with both a profile and a diameter, and a loft with fewer than two
profiles SHALL be errors with nothing built.

#### Scenario: A groove in a shaft
- **WHEN** a 20 mm diameter, 60 mm long shaft has a sketch of a 10 mm wide,
  2 mm deep groove with a centreline on its axis and `create_cut_revolve`
  runs with 360 degrees
- **THEN** the volume falls by pi (10^2 - 8^2) 10 = 1131.0 mm^3

#### Scenario: A channel along a path
- **WHEN** a block has a path along its bottom edge line and
  `create_cut_sweep` runs with `circular_diameter_mm` 6
- **THEN** the volume falls by half a 6 mm cylinder along the path

#### Scenario: A tapered pocket
- **WHEN** a block has a 20 mm square profile on its face and a 10 mm square
  profile 10 mm in, and `create_cut_loft` runs through both
- **THEN** the volume falls by the frustum, 2333.3 mm^3

### Requirement: Every adapter layer exposes the cuts
The base adapter interface, circuit breaker, connection pool, mock adapter
and real adapter SHALL each expose `create_cut_revolve`, `create_cut_sweep`
and `create_cut_loft`, the mock with the same names and errors.

#### Scenario: Mock cut
- **WHEN** the mock runs `create_cut_loft` with one profile
- **THEN** it reports that a loft needs two or more profiles
