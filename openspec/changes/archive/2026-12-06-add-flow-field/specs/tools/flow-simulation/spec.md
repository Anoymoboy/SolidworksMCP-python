# Spec Delta

## ADDED Requirements

### Requirement: Flow results are read anywhere in the fluid
The server SHALL register `get_flow_field` (optional `quantities`,
`points_mm`, `project`). For the project's latest solve it SHALL give each
quantity's minimum and maximum over the fluid with their locations in mm,
and each point's values (SI), marking points outside the fluid. An unknown
quantity, a bad point, or a project with no solve SHALL be errors. The
results file SHALL be read in a child process so nothing reaches the
server's standard output.

#### Scenario: Developed laminar flow on the pipe axis
- **WHEN** water at 0.01 m/s mean flows through a 10 mm pipe, and the
  axis is read at y = 100 and 150 mm
- **THEN** the pressure falls between them by 32 mu V / D^2 x 0.05 m
  (+-15 %), and the centre velocity is between 1.6 and 2 times the mean
  (twice in developed flow; the default mesh flattens the profile)

#### Scenario: A point outside the fluid
- **WHEN** a point lies in the pipe wall
- **THEN** it is marked outside the fluid with no values
