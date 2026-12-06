## ADDED Requirements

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
