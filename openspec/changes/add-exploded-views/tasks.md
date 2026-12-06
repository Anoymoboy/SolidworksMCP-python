# Tasks

## 1. Probe

- [x] 1.1 `spikes/assembly/probe_explode.py`: an explode step on one block
  along each axis; the step read back; positions exploded and collapsed;
  deleting a step. Verify: findings in `design.md` and the pitfalls.

## 2. Build

- [ ] 2.1 `exploded_views.py` and the real adapter. Verify: unit tests at
  100 %.
- [ ] 2.2 Every layer and the mock. Verify: base, wrapper and mock tests.
- [ ] 2.3 Tools, levels, hints, classifier rules, tool counts (285 → 289).
  Verify: tool tests.
- [ ] 2.4 Live test (`tests/live/test_live_sw_exploded_views.py`). Verify:
  passing live.

## 3. Close-out

- [ ] 3.1 Docs, the skill, pitfalls, API coverage.
- [ ] 3.2 Archive the change and sync the specs.
