# Tasks

Probe live; build every layer; unit tests at 100 % coverage with no pragmas;
live tests; docs; archive; push, PR, CI, merge. Probes run one case per
process on scratch documents closed without saving.

## 1. Probe

- [x] 1.1 `spikes/cut_features/probe_cut_features.py`: `revolve` (a groove
  in a shaft), `sweep` (a profile and a circular profile along a path) and
  `loft` (two square profiles). Verify: findings in `design.md` and the
  pitfalls catalogue, volumes against the hand values.

## 2. Build

- [x] 2.1 `cut_features.py` and the real adapter. Verify: unit tests at 100 %.
- [x] 2.2 Every layer and the mock. Verify: base, wrapper and mock tests.
- [x] 2.3 Tools, levels, hints, classifier rules, tool counts (264 → 267).
  Verify: tool tests.
- [x] 2.4 Live tests (`tests/live/test_live_sw_cut_features.py`). Verify:
  passing live.

## 3. Close-out

- [x] 3.1 Docs, the skill, pitfalls, API coverage.
- [x] 3.2 Archive the change and sync the specs.
