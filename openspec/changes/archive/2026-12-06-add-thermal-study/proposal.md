# Proposal

## Why

The simulation tools answer "will it hold" and "will it vibrate or buckle",
but not "how hot does it get". A heat sink, a bracket by a motor, a bar with
one hot end: each needs a steady-state thermal study. Nothing in the server
makes one, puts heat into faces or reads temperatures.

The SOLIDWORKS Simulation type library (`cosworks.tlb`, 2025, read
2026-12-06) has `swsAnalysisStudyTypeThermal` (3),
`ICWLoadsAndRestraintsManager.AddTemperature / AddHeatPower / AddHeatFlux /
AddConvection` and `ICWResults.GetMinMaxThermal`.

## What Changes

- **`create_study`** takes `study_type` `'thermal'` (steady state).
- **`add_thermal_load`** (new, 307 → 308): a fixed temperature (degC), heat
  power (W), heat flux (W/m^2) or convection (W/m^2.K to an ambient degC)
  on faces of a thermal study, read back.
- **`run_study`** checks a thermal study has a material and a temperature
  or convection (instead of a fixture and a load) before it solves.
- **`get_study_results`** gives a thermal study's `temperature_c` and
  `heat_flux_w_m2` (min, max and their nodes).

Not in this change: transient studies, radiation, contact resistance,
temperatures from a thermal study into a static one, and probing
temperatures at points.

No breaking changes.

## Capabilities

### New Capabilities
- `tools/thermal-simulation`: steady-state thermal studies with
  temperature, heat power, heat flux and convection, solved and read back.

## Impact

- A new `adapters/solidworks/simulation_thermal.py` mixin; `simulation.py`
  and `simulation_modes.py` gain the study type, the run check and the
  results; every adapter layer and the mock; the tool in
  `tools/simulation.py`.
- A live test on a steel bar against hand values; docs, the skill's
  simulation reference, pitfalls and the API coverage map.
