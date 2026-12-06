# Proposal

## Why

Motion studies drive parts with motors and gravity, but nothing stores
energy or pushes: a suspension, a return spring or a vibrating mount needs a
spring between two parts, and an actuator or a load needs a force.

`CreateDefinition(79)` (`swFmAEMLinearSpring`) gives
`ISimulationLinearSpringFeatureData`: `SetEndPoints`, `SpringConstant` and
`FreeLength`; `CreateDefinition(75)` (`swFmAEMLinearForce`) gives
`ISimulationForceFeatureData` (`sldworks.tlb`, 2025, read 2026-12-06).

## What Changes

- **`add_motion_spring`** (new, 326 → 327): a linear spring between a face
  of each of two components, rate in N/mm and free length in mm, read back.
- **`add_motion_force`** (new, 327 → 328): a constant force in N on a
  component's flat face, along its outward normal (negative pushes in).

Not in this change: torsional springs, dampers, torques and time-varying
forces.

No breaking changes.

## Capabilities

### Modified Capabilities
- `tools/motion-simulation`: linear springs and constant forces.

## Impact

- `motion_study.py` gains the spring and the force; every adapter layer and the mock; the
  tool in `tools/simulation.py`.
- Live tests of a block swinging on a spring and pushed by a force against
  hand curves; docs,
  the skill's simulation reference, pitfalls and the API coverage map.
