# Tasks

Probe live; build every layer; unit tests at 100 % coverage with no pragmas;
live tests; docs; archive; push, PR, CI, merge. Probes run one case per
process on scratch documents closed without saving, each with a time limit.

## 1. Probe

- [x] 1.1 `spikes/drawings/probe_balloons_auxiliary.py`: `balloons` (a
  two-part assembly drawing, `CreateAutoBalloonOptions` and `AutoBalloon5`
  with the view selected; the balloons read back; with a BOM table) and
  `auxiliary` (a part with a 45 degree chamfer face, its edge picked through
  the view, `CreateAuxiliaryViewAt2`). Verify: findings in `design.md` and
  the pitfalls catalogue.

## 2. Build

- [x] 2.1 Helpers and the real adapter: `create_auxiliary_view` in
  `drawing_views.py`, `add_balloons` in `drawing_balloons.py`. Verify: unit
  tests at 100 %.
- [x] 2.2 Every layer and the mock. Verify: base, wrapper and mock tests.
- [x] 2.3 Tools, levels, hints, classifier rules, tool counts (262 → 264).
  Verify: tool tests.
- [x] 2.4 Live tests (`tests/live/test_live_sw_balloons_auxiliary.py`).
  Verify: passing live.

## 3. Close-out

- [x] 3.1 Docs, the skill's drawing reference, pitfalls, API coverage.
- [x] 3.2 Commit the probe; archive the change and sync the specs.
