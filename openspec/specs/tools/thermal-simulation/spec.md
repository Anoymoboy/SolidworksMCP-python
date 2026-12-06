# tools/thermal-simulation Specification

## Purpose
Lets an agent find temperatures in a part, steady state or over time: a
thermal study with fixed temperatures, heat in and convection, solved and
read back.

## Requirements
### Requirement: Thermal studies are created, loaded, solved and read
`create_study` SHALL accept `study_type` `'thermal'`. The server SHALL
register `add_thermal_load` (`faces`, `load_type` temperature, heat_power,
heat_flux or convection, `value`, `ambient_c` for convection, optional
`study`), read back. `run_study` SHALL refuse a thermal study without a
material or without a temperature or convection. `get_study_results`
SHALL give a thermal study's `temperature_c` and `heat_flux_w_m2`. A load
on a study that is not thermal, a bad load type or value, and a missing
ambient for convection SHALL be errors.

#### Scenario: A bar heated at one end
- **WHEN** a 20 x 10 x 100 mm steel bar is held at 0 degC at one end and
  10 W goes into the other
- **THEN** the hot end reads 116.28 degC (P L / (k A)) and the heat flux
  50 000 W/m^2

#### Scenario: Convection
- **WHEN** one end is at 100 degC and the other has convection 25 W/m^2.K
  to 20 degC
- **THEN** the cooled end reads 95.6 degC

### Requirement: Every adapter layer exposes add_thermal_load
The base adapter interface, circuit breaker, connection pool, mock adapter
and real adapter SHALL each expose `add_thermal_load`, the mock with the
same names and errors.

#### Scenario: Mock thermal study
- **WHEN** the mock solves a thermal study with a temperature and heat power
- **THEN** it reads back temperatures

### Requirement: Transient thermal studies
The server SHALL register `set_thermal_transient` (`total_time_s`,
`time_step_s`, `initial_temperature_c`, optional `study`): it makes a
thermal study transient and puts the starting temperature on every solid
body, read back; a second call edits that temperature. `run_study` SHALL
refuse a transient study without a starting temperature and SHALL NOT
require a fixed temperature or convection for one. `get_study_results`
SHALL give a transient study's last step as `temperature_c` and
`heat_flux_w_m2`, and `history`, each step's `time_s`, `min_c` and
`max_c`. A study that is not thermal, a time step of 0 or less, a total
time below the step, more than 1000 steps and a temperature below
absolute zero SHALL be errors.

#### Scenario: A bar cools by convection
- **WHEN** a 20 x 10 x 100 mm steel bar starts at 100 degC with convection
  25 W/m^2.K to 20 degC on every face, 1000 s in 50 s steps
- **THEN** each step matches the backward-Euler lumped cool-down
  20 + 80 / (1 + 50/429)^n degC (28.8 degC at 1000 s)

### Requirement: Every adapter layer exposes set_thermal_transient
The base adapter interface, circuit breaker, connection pool, mock adapter
and real adapter SHALL each expose `set_thermal_transient`, the mock with
the same names and errors.

#### Scenario: Mock transient study
- **WHEN** the mock solves a transient thermal study
- **THEN** it reads back a history of steps
