# Design

## Probe Findings

Measured on Flow Simulation 2025, 2026-12-06
(`spikes/simulation/probe_flow_fluids.py`, `probe_flow_results.py`), the
10 mm pipe of add-flow-simulation:

- **Fluid.** The project's global initial conditions have no fluid
  parameters (types 9-16, 26, 27, 66, 94). A fluid subdomain (feature 11)
  has the fluid type (64) and one substance parameter (65) per project
  fluid; with the `internal_water` template the only one is
  `Pre-Defined\Water`. The fluids come from the template; the API cannot
  add one. Another fluid means another template.
- **Volume goal.** `CreateTemporaryFeature(13)` on the part body: the probe
  process crashed (segfault) reading the body list; not pursued.
- **Min and max.** `FDAResultHandler.GetParameterMinMax(marker)` returned
  `(0.0, 0.168)` m/s for velocity (marker 5) after `LoadResults(fld)`;
  `GetParameterMinMax4` wants the parameter's UUID
  (`GetVisualizationParameters().GetParamByMarkerId(5).UUID`), not the
  marker. `GetLocationofParameterMaximum(marker)` returns
  `(code, x, y, z)` in metres.
- **Points.** From the project's handler, `CreateParametersEvaluatorAtPoint
  (x, y, z, True).Evaluate2(marker)` returned `(True, 0.0)` everywhere. From
  `BaseApiObject.LoadFDAResultFile(path, True)` it read 0.160 m/s and
  101 327.07 Pa on the axis at y = 150 mm; a point in the wall or outside
  the part raises on creating the evaluator.
- **The file.** `FDAProject.EnumFDAResultFiles()` lists
  `GetPathToFDAResultFile()` with `GetIterationsNumber()`: `r_000000.fld`
  (0 iterations, the start) and `1.fld` (46, the solve).
- **Standard output.** Loading a results file prints the viewer's log from
  native code to the process's standard output, during the load and when
  the objects are released; redirecting file descriptor 1 around the call
  did not catch all of it. Reading goals (add-flow-simulation) prints
  nothing.

## Decisions

### D1. A child process reads the file

The MCP server talks over standard output, so the file is read by
`python -m solidworks_mcp.adapters.solidworks.flow_field` with its output
captured (stdin closed, no window); it prints one JSON line the server
parses. It needs neither SOLIDWORKS nor the server's COM thread.

### D2. The latest solve

The file is the project's result file with the most iterations; none means
the project was not solved.

### D3. Quantities and units

By name, mapped to the `FWVisualizationParametersMarkers`; SI values,
locations and points in mm (model coordinates).

### D4. The fluid stays the template's

Documented with the template route; no tool pretends to switch it.
