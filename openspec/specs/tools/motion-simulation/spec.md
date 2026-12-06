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

### Requirement: Linear springs in motion studies
The server SHALL register `add_motion_spring` (`component_a`,
`face_point_a_mm`, `component_b`, `face_point_b_mm`, `stiffness_n_mm`,
`free_length_mm`, optional `study`), read back. The same component at both
ends, a stiffness of 0 or less and a negative free length SHALL be errors.
Every adapter layer SHALL expose it, the mock with the same errors.

#### Scenario: A block swings on a spring
- **WHEN** a 0.1872 kg block that slides along y hangs on a 0.01 N/mm
  spring stretched 10 mm, with no gravity, for 2 s
- **THEN** its position follows y0 - 10 + 10 cos(7.309 t) mm

### Requirement: Constant forces in motion studies
The server SHALL register `add_motion_force` (`component`, `face_point_mm`,
`force_n`, optional `study`), along the flat face's outward normal (negative
into it), read back. A force of 0 and a face that is not flat SHALL be
errors. Every adapter layer SHALL expose it, the mock with the same errors.

#### Scenario: A force pushes a block
- **WHEN** 1 N acts on a 0.1872 kg block that slides along y, no gravity
- **THEN** it moves F t^2 / (2 m): 2 670.9 mm in 1 s; -1 N moves it back
