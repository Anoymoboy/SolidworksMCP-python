# Design

## Probes (2026-12-06, `spikes/simulation/probe_motion_torque.py`, `probe_motion_damper.py`)

- Torque: the force data with `ForceType` 1; `ActionLocation` and
  `ActionDirection` the free disc's cylinder, `FunctionConstantValue` 0.001:
  58.45 deg at 0.2 s (hand alpha t^2 / 2 with alpha = T / I = 51.01 rad/s^2;
  m = 0.09802 kg, I = 1.9604e-5 kg.m^2). Later frames matched after
  unwrapping.
- Damper: `SetEndPoints` the spring's faces, `DampingConstant` 0.5 (N.s/m)
  beside the 10 N/m spring: 69.633 mm at 0.4 s, hand 69.63 (zeta 0.1827).
- Adding the damper, `CreateFeature` returned the spring's feature (its
  name read LinearSpring1). The last item of `GetMotionFeatures` was not the
  damper either; the name the list did not have before is.

## Decisions

- N.m for torque (as `add_load`'s torque), N.s/mm for damping (with
  `add_motion_spring`'s N/mm).
- A torque goes on a cylindrical face only; a damper's ends are checked as
  a spring's.
- `new_feature` adds a feature, checks the count grew and names it by set
  difference; motors, springs and forces use it too.
