# Tasks

Probe live; build every layer; unit tests at 100 % coverage with no pragmas;
live tests; docs; archive; push, PR, CI, merge. Probes run one case per
process on scratch documents closed without saving.

## 1. Probe

- [ ] 1.1 `spikes/sketch_edits/probe_sketch_corners.py`: `fillet`,
  `chamfer` (both types) and `split` on a Front Plane rectangle and a line.
  Verify: findings in `design.md` and the pitfalls catalogue, volumes
  against the hand values.

## 2. Build

- [ ] 2.1 The three edits in `sketch_edits.py`. Verify: unit tests at 100 %.
- [ ] 2.2 Every layer and the mock. Verify: base, wrapper and mock tests.
- [ ] 2.3 Tools, levels, hints, classifier rules, tool counts (267 → 270).
  Verify: tool tests.
- [ ] 2.4 Live tests (`tests/live/test_live_sw_sketch_corners.py`). Verify:
  passing live.

## 3. Close-out

- [ ] 3.1 Docs, the skill, pitfalls, API coverage.
- [ ] 3.2 Archive the change and sync the specs.
