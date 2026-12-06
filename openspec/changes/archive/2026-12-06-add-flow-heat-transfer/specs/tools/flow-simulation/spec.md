# Spec Delta

## ADDED Requirements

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
