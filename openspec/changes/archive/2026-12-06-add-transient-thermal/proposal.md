# Proposal

## Why

Thermal studies are steady state only: they give the temperature a part
settles to, not how long it takes. "How long does this bar take to cool to
40 degC?" or "how hot is the housing after 10 minutes of heating?" need a
transient study, with time steps and a starting temperature.

The Simulation type library (`cosworks.tlb`, 2025, read 2026-12-06) has
`ICWThermalStudyOptions.SolutionType` (`swsThermalSolutionTypeTransient`
0), `TotalTime` and `TimeIncrement`; `ICWTemperature.TemperatureType`
(`swsTemperatureTypeInital` 0) makes a temperature load the initial
temperature; `ICWResults.GetMinMaxThermal` reads each step.

## What Changes

- **`set_thermal_transient`** (new, 320 → 321): makes a thermal study
  transient: total time and time step (s), and the part's starting
  temperature (degC) on every solid body, read back.
- **`run_study`** on a transient study needs the starting temperature (no
  fixed temperature or convection required: heat into an insulated part
  is a valid transient).
- **`get_study_results`** on a transient study gives the last step's
  `temperature_c` and `heat_flux_w_m2`, plus `history`: each step's time
  and minimum and maximum temperature.
- **`add_thermal_load`**'s list of loads names the starting temperature
  `initial_temperature`.

Not in this change: time curves on loads, thermostats, a temperature from
another study, and transient studies on assemblies.

No breaking changes.

## Capabilities

### Modified Capabilities
- `tools/thermal-simulation`: transient thermal studies.

## Impact

- A new `adapters/solidworks/simulation_transient.py` mixin;
  `simulation_thermal.py` (the initial temperature, the run check and the
  results by step); every adapter layer and the mock; the tool in
  `tools/simulation.py`.
- A live test: a steel bar cooling by convection against the lumped
  cool-down; docs, the skill's simulation reference, pitfalls and the API
  coverage map.
