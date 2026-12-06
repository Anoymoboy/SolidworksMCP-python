# tools/thermal-simulation Specification

## Purpose
Lets an agent find steady-state temperatures in a part: a thermal study
with fixed temperatures, heat in and convection, solved and read back.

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
