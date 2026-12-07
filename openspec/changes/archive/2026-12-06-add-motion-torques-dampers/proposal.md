# Proposal

## Why

Motion studies have motors (fixed speed), springs and forces, but nothing
that spins a part up from a torque, and nothing that takes energy out: a
damped suspension or a shock absorber needs a damper.

`CreateDefinition(76)` (`swFmAEMTorque`, `ISimulationForceFeatureData`) and
`CreateDefinition(83)` (`swFmAEMLinearDamper`,
`ISimulationDamperFeatureData`) in `sldworks.tlb` (2025, read 2026-12-06).

## What Changes

New tools (328 → 330):
- **`add_motion_torque`**: a constant torque in N.m about a component's
  cylindrical face's axis (negative the other way), read back.
- **`add_motion_damper`**: a linear damper between faces of two components,
  N.s/mm, read back.
- The motion tools name a new feature from the study's feature list:
  `CreateFeature` can return an older feature.

Not in this change: torsional dampers and springs, time-varying loads.

No breaking changes.

## Capabilities

### Modified Capabilities
- `tools/motion-simulation`: torques and dampers.

## Impact

- `motion_study.py`; every adapter layer and the mock; the tools in
  `tools/simulation.py`.
- Live tests of a disc spun up by a torque and a damped spring swing
  against hand curves; docs, the skill's simulation reference, pitfalls and
  the API coverage map.
