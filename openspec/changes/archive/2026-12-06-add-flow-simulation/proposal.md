# Proposal

## Why

The simulation tools cover stress, vibration, buckling and heat in solids,
but nothing about a fluid moving through a part: the pressure drop along a
pipe or manifold, or the flow out of each outlet. SOLIDWORKS Flow
Simulation is installed with this SOLIDWORKS and its documented API
(`NIKCommonApi2.BaseApiObject`, registered with the add-in) builds a
project, its boundary conditions and goals, solves it and reads the goals.

## What Changes

Five new tools (308 → 313):

- **`create_flow_project`**: an internal-flow project on the open, saved
  part, from the installed `internal_water` template or a given `.fwp`.
- **`add_flow_boundary`**: an inlet (velocity, volume flow or mass flow),
  an outlet (the same three) or a pressure opening (environment, static or
  total pressure) on faces, value in SI, read back.
- **`add_flow_goal`**: a surface goal on faces: static, total or dynamic
  pressure, velocity, volume flow, mass flow or temperature; average,
  minimum, maximum or bulk average.
- **`run_flow_project`**: rebuilds the project (domain and mesh reset for
  the current geometry), solves it, and returns the goals.
- **`get_flow_results`**: the goals of the last solve, in SI.

Not in this change: external flow, gases and other fluids beyond the
template, heat transfer, rotating regions, fans, porous media, volume
goals, plots and cut plots, and assemblies.

No breaking changes.

## Capabilities

### New Capabilities
- `tools/flow-simulation`: internal-flow projects on parts with inlets,
  outlets and pressure openings, surface goals, solved and read back.

## Impact

- A new `adapters/solidworks/flow_simulation.py` mixin; every adapter
  layer and the mock; five tools in `tools/simulation.py`.
- A live test on a straight pipe against the laminar pressure drop worked
  out by hand; docs, the skill's simulation reference, pitfalls and the API
  coverage map.
