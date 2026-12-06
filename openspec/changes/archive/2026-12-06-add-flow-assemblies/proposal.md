# Proposal

## Why

Real flow paths (valves, manifolds, housings with covers) are assemblies.
The flow tools refused anything but a part.

## What Changes

- Every flow tool works on an open, saved assembly as well as a part.
- On an assembly, `faces` items are `{"component", "point_mm"}` (the point
  in that part's own coordinates), as in the Simulation tools; a bare point
  is refused with that hint.

No new tools; no breaking changes.

## Capabilities

### Modified Capabilities
- `tools/flow-simulation`: assemblies.

## Impact

- `flow_simulation.py` (the document check and face resolution through
  `simulation_assembly`), the mock; a live test with the pipe in an
  assembly.
