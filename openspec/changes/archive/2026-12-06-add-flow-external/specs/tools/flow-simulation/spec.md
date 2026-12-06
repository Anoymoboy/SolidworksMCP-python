# Spec Delta

## ADDED Requirements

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
