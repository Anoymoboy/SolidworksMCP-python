# tools/fatigue-simulation Specification

## Purpose
Lets an agent find how many load cycles a part survives: a fatigue study
that cycles a solved static study, solved and read back.

## Requirements
### Requirement: Fatigue studies are created, given events, solved and read
`create_study` SHALL accept `study_type` `'fatigue'`. The server SHALL
register `add_fatigue_event` (`static_study`, `cycles`, `loading`
fully_reversed, zero_based or ratio, `loading_ratio` for ratio, `scale`,
`strength_reduction_factor`, optional `study`), read back. `run_study`
SHALL refuse a fatigue study without an event and SHALL name the materials
with an S-N curve when the material has none. `get_study_results` SHALL
give a fatigue study's `life_cycles`, `damage_percent` and `load_factor`.
An event on a study that is not fatigue, a study to cycle that is not
static, bad cycles, loading, ratio, scale or reduction factor SHALL be
errors.

#### Scenario: A bar cycled at its static stress
- **WHEN** a 7075-T6 (SN) bar at a uniform 250 MPa is cycled fully reversed
  50 000 times
- **THEN** the life is 1e5 cycles (the S-N curve at 250 MPa), the damage
  50 % and the load factor 1.088

#### Scenario: A strength reduction factor
- **WHEN** the same event has Kf 0.8
- **THEN** the life is the curve's at 250 / 0.8 MPa, 1.30e4 cycles

### Requirement: Every adapter layer exposes add_fatigue_event
The base adapter interface, circuit breaker, connection pool, mock adapter
and real adapter SHALL each expose `add_fatigue_event`, the mock with the
same names and errors.

#### Scenario: Mock fatigue study
- **WHEN** the mock solves a fatigue study with an event
- **THEN** it reads back a life and damage
