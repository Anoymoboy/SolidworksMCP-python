# Proposal

## Why

Internal flow needs a closed fluid space: a pipe, duct or housing needs its
openings capped before Flow Simulation can fill it, and Flow Simulation's
Create Lids has no API. Modelling the caps by hand takes several sketch and
feature calls per opening.

The plan also named rotating regions; the probes found no API route (see
Design).

## What Changes

- **`add_flow_lids`** (new, 319 → 320): for each flat face around an opening
  (a pipe's ring-shaped end), a lid that covers the face and grows outward
  by `thickness_mm`, checked to stay one body and grow outward; returns each
  lid's volume.

Not in this change: rotating regions and moving walls (no API route),
lids on curved faces, lids on assembly components.

No breaking changes.

## Capabilities

### Modified Capabilities
- `tools/flow-simulation`: lids.

## Impact

- `adapters/solidworks/flow_lids.py`; every adapter layer and the mock; the
  tool in `tools/simulation.py`; a live test that caps an open tube and solves
  it; docs, skill, pitfall #88.
