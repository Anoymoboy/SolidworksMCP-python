# Proposal

## Why

The flow tools handle flow inside a part. Many questions are about flow
around one: the drag on a body in wind or water, the lift on a fin. And a
coarse default mesh limits accuracy with nothing to change it.

## What Changes

- **`set_flow_ambient`** (new): the free stream of an external project (or
  the starting state of an internal one): velocity, pressure, temperature,
  read back.
- **`set_flow_mesh`** (new): the global mesh level, 1 (coarse) to 7 (fine).
- **`add_flow_goal`** takes `force`, `force_x`, `force_y`, `force_z`: the
  fluid's force on faces (drag and lift), in N.
- **`run_flow_project`** no longer asks for a pressure opening when the
  project has no inlets or outlets (external flow).
- External flow and other fluids come from templates. Two were made in the
  Flow Simulation wizard on this machine (`external_air`, `internal_air`,
  Project > Create Template); the docs say how.

316 → 318 tools. Not in this change: local mesh refinement, moving
reference frames, transient runs.

No breaking changes.

## Capabilities

### Modified Capabilities
- `tools/flow-simulation`: external flow, forces, ambient conditions, mesh
  level.

## Impact

- A new `adapters/solidworks/flow_conditions.py` mixin; force goals and the
  run rule in `flow_simulation.py`; every adapter layer and the mock; two
  tools in `tools/simulation.py`.
- A live sphere-drag test against the drag correlation; docs, skill,
  pitfall #87.
