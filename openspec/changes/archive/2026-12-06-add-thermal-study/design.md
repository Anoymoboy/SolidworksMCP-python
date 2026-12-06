# Design

## Probe Findings

Measured on SOLIDWORKS 2025, 2026-12-06
(`spikes/simulation/probe_thermal.py`), a 20 x 10 x 100 mm Plain Carbon
Steel bar (k = 43 W/m.K):

- `CreateNewStudy3(name, 3, 0, err)` made a thermal study;
  `ThermalStudyOptions.SolutionType` read 1 (steady state).
- `AddTemperature(faces, err)` / `AddHeatPower` / `AddConvection` returned
  the load with error 0. Between `TemperatureBeginEdit()` and
  `TemperatureEndEdit()` (returns 0), `Unit = 2` (Celsius) and
  `TemperatureValue` stuck; `HPValue` is watts; `ConvectionCoefficient`
  W/m^2.K and `BulkAmbientTemperature` kelvin (293.15 read back).
- `RunAnalysis()` returned 0 with no fixture.
- `GetMinMaxThermal(0 TEMP, step, null, 2 Celsius, err)`: step 0, -1 and 2
  gave error 2; step 1 gave `(1, -6e-06, 3, 116.279)`: 0 degC at one end
  and 10 W into the other, hand P L / (k A) = 116.28. Component 8 (HFLUXN)
  gave 50 000 W/m^2 (10 W / 2 cm^2).
- 100 degC and convection 25 W/m^2.K at 20 degC: 95.604 degC at the cooled
  end (hand 95.6) and 1 890.1 W/m^2.

## Decisions

### D1. Thermal loads by one tool

`add_thermal_load` with `load_type` keeps the four loads in one place,
each read back after its EndEdit; the value must match.

### D2. The run check

A steady-state study needs somewhere heat leaves: `run_study` refuses a
thermal study without a temperature or convection (the loads are told
apart by their value property), so the solver is never asked an
unsolvable problem.

### D3. Results

Temperature in degC and normal heat flux in W/m^2, min and max with their
nodes, plus the mesh counts.
