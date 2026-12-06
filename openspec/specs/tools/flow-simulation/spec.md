# tools/flow-simulation Specification

## Purpose
Lets an agent find how a fluid flows through and around a part: an internal-flow
project with inlets, outlets and pressure openings, surface goals, solved
and read back, results read anywhere in the fluid, and heat transfer.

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

### Requirement: Heat transfer in flow projects
The server SHALL register `set_flow_heat_transfer` (`conduction`,
optional `solid_material` and `project`) and `add_flow_heat_source`
(`faces`, `kind` power or heat_flux, `value`, optional `project`), each read
back. `add_flow_boundary` SHALL take an optional `temperature_k` on inlets
and pressure openings; `add_flow_goal` SHALL take `solid_temperature`;
`get_flow_field` SHALL take `fluid_temperature` and `solid_temperature`.
Conduction with no solid material, an unknown material, kind or value, and
a temperature on an outlet SHALL be errors.

#### Scenario: A heated pipe
- **WHEN** water enters an aluminium pipe at 300 K and 1 W goes into its
  outer face with conduction on
- **THEN** the outlet's bulk temperature is 300 K + P / (m cp) (+-8 %) and
  the wall is hotter than the water leaving

### Requirement: External flow, forces, ambient and mesh level
The server SHALL register `set_flow_ambient` (any of `velocity_mps`,
`pressure_pa`, `temperature_k`, optional `project`) and `set_flow_mesh`
(`level` 1-7, optional `project`), each read back. `add_flow_goal` SHALL
take `force`, `force_x`, `force_y` and `force_z` (N, totals).
`run_flow_project` SHALL require a pressure opening only when the project
has inlets or outlets. No ambient value, a bad one, and a mesh level outside
1-7 SHALL be errors.

#### Scenario: Drag on a sphere
- **WHEN** air at 0.075 m/s flows past a 20 mm sphere in a project from an
  external air template
- **THEN** the X force is the Schiller-Naumann drag 1.167e-6 N (+-15 %)
  and the side force is under 5 % of it

### Requirement: Flow results are drawn on a plane
The server SHALL register `export_flow_plot` (`quantity`, `plane` xy, yz or
xz, `offset_mm`, `bounds_mm`, `output_path` .png, optional `pixels` and
`project`). It SHALL write a PNG colour map of the quantity over the plane
from the project's latest solve, sampled in a child process, and return the
range drawn and the share of the plane in the fluid. A plane that misses the
fluid, bad bounds, size or path SHALL be errors.

#### Scenario: Velocity along a pipe
- **WHEN** the solved 10 mm pipe is drawn on the xy plane through its axis
  over a 12 x 204 mm frame
- **THEN** the PNG's maximum matches `get_flow_field`'s and about 80 % of it
  is fluid

### Requirement: Flow projects on assemblies
Every flow tool SHALL accept an active assembly as well as a part. On an
assembly, face items SHALL be `{"component", "point_mm"}`; a bare point
SHALL be an error naming the form.

#### Scenario: A pipe in an assembly
- **WHEN** the 10 mm pipe is inserted into an assembly and its caps carry
  the inlet, the opening and the goals as component faces
- **THEN** the solved drop is the part's (0.70 Pa within 10 %)

### Requirement: Openings are closed with lids
The server SHALL register `add_flow_lids` (`face_points_mm`, optional
`thickness_mm`, 3 by default). For each point on a flat face around an
opening it SHALL add a lid covering the face, grown outward by the
thickness, and return the volume added. A curved face, a face with no
opening, a lid that makes a second body or does not grow the part outward,
and a document that is not a part SHALL be errors.

#### Scenario: An open tube made ready for internal flow
- **WHEN** both ring-shaped ends of a 10 mm bore tube get 3 mm lids and the
  tube is solved with water at 0.01 m/s through them
- **THEN** each lid adds pi 15^2 3 mm^3 and the drop is the capped pipe's
  (0.70 Pa within 10 %)
