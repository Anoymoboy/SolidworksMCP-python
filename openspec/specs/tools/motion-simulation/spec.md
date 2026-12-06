# tools/motion-simulation Specification

## Purpose
Lets an agent see how an assembly moves over time: a Motion Analysis study
with gravity and rotary motors, calculated and read back as positions.

## Requirements
### Requirement: Motion Analysis studies are made, driven, calculated and read
The server SHALL register `create_motion_study` (`name`, `duration_s`,
`gravity`), `add_motion_motor` (`component`, `face_point_mm`, `speed_rpm`,
`study`), `run_motion_study` (`study`) and `get_motion_results`
(`components`, `study`, `max_samples`). A study SHALL be refused when
SOLIDWORKS does not make it Motion Analysis; a motor on a fixed component or
a face that is not cylindrical SHALL be refused. `get_motion_results` SHALL
give each component's `displacement_mm`, `rotation_deg`, average speeds and
`frames` (`time_s`, `origin_mm`, `rotation_deg`). The tools SHALL work on an
assembly only.

#### Scenario: A motor turns a hinged disc
- **WHEN** a disc mated concentric and coincident to a fixed one has a
  60 rpm motor for 1 s
- **THEN** it turns 360 degrees, 72 every 0.2 s, and does not move

#### Scenario: Gravity drops a free part
- **WHEN** a free disc is in a 1 s study with gravity -y
- **THEN** it falls g t^2 / 2 = 4 903.3 mm

### Requirement: Every adapter layer exposes the motion tools
The base adapter interface, circuit breaker, connection pool, mock adapter
and real adapter SHALL each expose `create_motion_study`,
`add_motion_motor`, `run_motion_study` and `get_motion_results`, the mock
with the same names and errors.

#### Scenario: Mock motion study
- **WHEN** the mock calculates a study with a motor and gravity
- **THEN** the motored component turns at its speed and a free one falls
