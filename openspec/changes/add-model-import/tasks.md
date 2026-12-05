# Tasks

Probe live; build every layer; unit tests at 100 % coverage with no pragmas;
live tests; docs; archive; push, PR, CI, merge. Probes run one case per
process on scratch documents closed without saving.

## 1. Probe

- [ ] 1.1 `spikes/import/probe_import.py`: export a block to STEP, IGES and
  Parasolid; import each through `LoadFile4`, `OpenDoc6` (3D Interconnect
  off) and the shell route; volumes against the block's. Verify: findings
  in `design.md` and the pitfalls catalogue.

## 2. Build

- [ ] 2.1 `model_import.py` and the real adapter. Verify: unit tests at
  100 %.
- [ ] 2.2 Every layer and the mock. Verify: base, wrapper and mock tests.
- [ ] 2.3 The tool, level, hints, classifier rules, tool counts
  (279 → 280). Verify: tool tests.
- [ ] 2.4 Live tests (`tests/live/test_live_sw_model_import.py`). Verify:
  passing live.

## 3. Close-out

- [ ] 3.1 Docs, the skill, pitfalls; the API coverage map brought up to
  date.
- [ ] 3.2 Archive the change and sync the specs.
