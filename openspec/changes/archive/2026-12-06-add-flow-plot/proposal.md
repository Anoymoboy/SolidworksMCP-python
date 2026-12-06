# Proposal

## Why

A flow result is easiest to judge as a picture: where the flow speeds up,
separates or heats. The documented Flow Simulation API has no cut-plot
export, but it reads any quantity at any point of a solved result.

## What Changes

- **`export_flow_plot`** (new, 318 → 319): samples a quantity on a grid
  across a plane through the part (xy, yz or xz at an offset, within
  bounds) and writes a PNG: blue (low) to red (high), grey outside the
  fluid, a colour bar on the right; returns the range drawn and the share
  of the plane in the fluid.

The PNG is written with the standard library (no imaging dependency).

Not in this change: vectors, streamlines, text labels on the image, planes
not aligned with the axes.

No breaking changes.

## Capabilities

### Modified Capabilities
- `tools/flow-simulation`: result pictures.

## Impact

- `adapters/solidworks/flow_plot.py` (drawing and the method); the child
  reader in `flow_field.py` samples a grid; every adapter layer and the
  mock; the tool in `tools/simulation.py`.
- The live pipe test draws the velocity on the axial plane.
