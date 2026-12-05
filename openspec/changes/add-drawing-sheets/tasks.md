# Tasks

Probe live; build every layer; unit tests at 100 % coverage with no pragmas;
live tests; docs; archive; push, PR, CI, merge. Probes run one case per
process on scratch documents closed without saving.

## 1. Probe

- [ ] 1.1 `spikes/drawings/probe_sheets.py`: `add` (NewSheet4, named and
  unnamed; names, current sheet, properties, views per sheet), `delete`
  (a sheet with a view; the last sheet). Verify: findings in `design.md`
  and the pitfalls catalogue.

## 2. Build

- [ ] 2.1 The sheet operations in `drawing_sheet.py`. Verify: unit tests at
  100 %.
- [ ] 2.2 Every layer and the mock. Verify: base, wrapper and mock tests.
- [ ] 2.3 Tools, levels, hints, classifier rules, tool counts (273 → 277).
  Verify: tool tests.
- [ ] 2.4 Live tests (`tests/live/test_live_sw_drawing_sheets.py`). Verify:
  passing live.

## 3. Close-out

- [ ] 3.1 Docs, the skill, pitfalls, API coverage.
- [ ] 3.2 Archive the change and sync the specs.
