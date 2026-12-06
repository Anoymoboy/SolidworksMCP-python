# Design

## Probe Findings

Measured on Flow Simulation 2025, 2026-12-06
(`spikes/simulation/probe_flow_external.py`,
`probe_flow_external_drag.py`):

- **No API switch to external.** `ExportParametersToFile(path, -1)` wrote
  208 kB of materials and features, no analysis type; nothing in the
  documented API sets it. The wizard does: on a scratch cube, External +
  Air, then Project > Create Template saved `external_air.fwp`; Internal +
  Air saved `internal_air.fwp` (it warned the cube has no inner volume, which
  does not matter for a template). Both sit in the template folder beside
  `internal_water.fwp`.
- **Ambient.** `GlobalInitialConditions` (through
  `GetInterface("IParametrizedFeature")`): 9 pressure 101 325, 10
  temperature 293.2, 11-13 velocity 0. `SetValue(0.075)` on 11 read back.
- **Forces.** A surface goal with `SetParameter(10)` (X force) is
  `SG Force (X) 1`; `SetValueToCalculate` returns 4 (a total). On a 20 mm
  sphere in 0.075 m/s air (Re 99): 1.037e-6 N; Y force -1.6e-8. Hand
  (Schiller-Naumann, Cd 1.097): 1.167e-6 N; about 11 % less.
- **Mesh.** `GlobalMeshSettings` has parameter 7 (level, `LongValue` 3);
  `SetLongValue(5)` read 5. At level 5: drag 1.047e-6 N, Y force -5e-12;
  the gap to the correlation is not the mesh.
- An external project solved with no boundary conditions.

## Decisions

### D1. Ambient as one tool

Velocity, pressure and temperature, any of them, read back: the same
settings are the free stream (external) or the starting state (internal).

### D2. Forces are totals

Force goals take no `calculate`, like the flows.

### D3. The run rule

A pressure opening is required only when the project has inlets or
outlets; with no openings the flow is set by the ambient conditions.

### D4. Templates, documented

The tools take a template by name or path; the docs explain making one in
the wizard. The live sphere test skips when `external_air` is missing.
