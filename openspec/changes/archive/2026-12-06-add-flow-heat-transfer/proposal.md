# Proposal

## Why

Flow Simulation solves heat in the fluid and through the part's solid
together: how warm the coolant gets, how hot a heated wall runs. The flow
tools so far solve flow only, at the template's temperature.

## What Changes

- **`set_flow_heat_transfer`** (new): heat conduction through the part's
  solid on or off, and the solid's material from the engineering database
  (`Metals\Aluminum` ...), read back.
- **`add_flow_heat_source`** (new): a surface heat source on faces, a power
  (W) or a heat flux (W/m^2), negative to take heat out, read back.
- **`add_flow_boundary`** takes `temperature_k`: the temperature of the
  fluid coming in at an inlet or pressure opening.
- **`add_flow_goal`** takes `solid_temperature`; **`get_flow_field`** takes
  `fluid_temperature` and `solid_temperature`.

314 → 316 tools. Not in this change: volume heat sources, wall heat
transfer coefficients and wall temperatures, radiation, per-body materials.

No breaking changes (`temperature_k` is optional).

## Capabilities

### Modified Capabilities
- `tools/flow-simulation`: heat transfer.

## Impact

- A new `adapters/solidworks/flow_heat.py` mixin; `flow_simulation.py`
  (inlet temperature, the solid temperature goal), `flow_field.py`; every
  adapter layer and the mock; two tools and two changed inputs in
  `tools/simulation.py`.
- A live heated-pipe test against the energy balance; docs, the skill's
  simulation reference, pitfall #86.
