# tools/flow-simulation Specification

## Purpose
Lets an agent find how a fluid flows through a part: an internal-flow
project with inlets, outlets and pressure openings, surface goals, solved
and read back.

## Requirements

### Requirement: Internal-flow projects are created, set up, solved and read
The server SHALL register `create_flow_project` (`name`, optional
`template`), `add_flow_boundary` (`faces`, `condition`, `value`, optional
`project`), `add_flow_goal` (`faces`, `parameter`, optional `calculate`
and `project`), `run_flow_project` (optional `project`) and
`get_flow_results` (optional `project`). An unsaved part, a project name
already used, an unknown condition, parameter or calculation, a value out
of range, and a run with no pressure opening or no goal SHALL be errors.
Goal values SHALL be SI with their unit.

#### Scenario: Laminar flow through a pipe
- **WHEN** water enters a 10 mm bore, 200 mm long at 0.01 m/s and leaves
  through an environment pressure, and the project is solved
- **THEN** the inlet's average static pressure is 0.70 Pa (+-10 %) above
  the outlet's (32 mu L V / D^2 plus the entrance) and the outlet volume
  flow is 7.854e-7 m^3/s (+-3 %)

#### Scenario: A run that cannot solve
- **WHEN** a project has an inlet but no pressure opening
- **THEN** `run_flow_project` refuses it and says what is missing

### Requirement: Every adapter layer exposes the flow tools
The base adapter interface, circuit breaker, connection pool, mock adapter
and real adapter SHALL each expose the five flow methods, the mock with
the same names and errors.

#### Scenario: Mock flow project
- **WHEN** the mock solves a project with an inlet, a pressure opening and
  a goal
- **THEN** it returns the goal values
