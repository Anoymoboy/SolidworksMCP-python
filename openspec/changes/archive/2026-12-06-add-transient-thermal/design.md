# Design

## Probe (2026-12-06, `spikes/simulation/probe_thermal_transient.py`)

A 20 x 10 x 100 mm Plain Carbon Steel bar, convection 25 W/m^2.K to 20
degC on all six faces:

- `ThermalStudyOptions` defaults to `SolutionType` 1, `TotalTime` 1,
  `TimeIncrement` 0.1; setting 0, 1000 and 50 reads back.
- `AddTemperature` on the solid body, then `TemperatureType` 0 and
  `TemperatureValue` 100 (Celsius) inside the edit pair: the initial
  temperature. A body temperature left at type 1 (fixed) makes the solve
  fail (`RunAnalysis` 3).
- Solved: `GetMaximumAvailableSteps` 20; `GetMinMaxThermal` steps 1-20
  (0 and 21 error 2). `GetTimeOrFrequencyAtEachStep2` errors (4) for a
  thermal study: a step's time is step x increment.
- Step 20 (1000 s) reads 28.74-28.91 degC. Lumped (Bi = 0.0018), tau =
  rho c V / (h A) = 429 s. The solver steps backward Euler: 20 + 80 /
  (1 + 50/429)^20 = 28.8 degC; the exact curve 20 + 80 e^(-1000/429) is
  27.8 degC.

## Decisions

- **One tool** sets the solution, times and starting temperature together:
  a transient study without a starting temperature cannot solve. A second
  call edits the existing initial temperature instead of adding another.
- **Whole part**: the starting temperature goes on every solid body
  (`IPartDoc.GetBodies2`). Parts only.
- **Limits**: time step > 0, total time >= step, at most 1000 steps.
- **Classification**: a temperature load with `TemperatureType` 0 is
  `initial_temperature`, not a boundary.
- **Results**: the last step is the headline (as steady state's step 1);
  `history` lists every step `{step, time_s, min_c, max_c}`.
