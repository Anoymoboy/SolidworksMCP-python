# Tasks

## 1. Probe

- [x] 1.1 `spikes/simulation/probe_motion_spring.py`: the spring's
  defaults, units and swing against the hand curve.
- [x] 1.2 `spikes/simulation/probe_motion_force.py`: a force's settings and
  push against F t^2 / (2 m).

## 2. Build

- [x] 2.1 `add_motion_spring` and `add_motion_force` in `motion_study.py`; every layer and the
  mock. Verify: unit tests at 100 %.
- [x] 2.2 The tool, level, hint, classifier rules, tool counts (326 → 328).
  Verify: tool tests.
- [x] 2.3 Live tests (`test_a_spring_swings_a_block`,
  `test_a_force_pushes_a_block`). Verify: passing live.

## 3. Close-out

- [x] 3.1 Docs, the skill's simulation reference, pitfalls, API coverage.
- [x] 3.2 Archive the change and sync the specs.
