## ADDED Requirements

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
