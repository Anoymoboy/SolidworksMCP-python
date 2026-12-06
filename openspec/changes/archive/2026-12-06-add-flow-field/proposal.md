# Proposal

## Why

The flow tools read results only through goals placed on faces before the
solve. An agent cannot ask "how fast is it at the centre of the pipe",
"where is the pressure highest" or check a velocity profile after solving.
The documented Flow Simulation API reads any quantity at any point of a
solved project's results file, and the minimum and maximum over the fluid
with where they are.

The change was also to let the fluid be chosen (air, other liquids). The
API does not allow it: see Design.

## What Changes

- **`get_flow_field`** (new, 313 → 314): for a solved flow project, the
  minimum and maximum of chosen quantities (pressure, total and dynamic
  pressure, temperature, density, velocity and its components, vorticity)
  over the fluid with their locations (mm), and their values at given
  points (mm); a point outside the fluid says so.
- The docs say how to use another fluid: a template made in the Flow
  Simulation wizard, passed to `create_flow_project`'s `template`.

Not in this change: choosing the fluid by name (no API route), volume
goals, plots, values along a line beyond the points given.

No breaking changes.

## Capabilities

### Modified Capabilities
- `tools/flow-simulation`: results anywhere in the fluid.

## Impact

- A new `adapters/solidworks/flow_field.py` (the child-process reader) and
  the method in `flow_simulation.py`; every adapter layer and the mock; the
  tool in `tools/simulation.py`.
- The live pipe test gains the centre-line velocity and pressure gradient
  against hand values; docs, the skill's simulation reference, pitfall #85.
