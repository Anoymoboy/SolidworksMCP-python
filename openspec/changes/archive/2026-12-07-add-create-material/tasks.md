# Tasks

## 1. Probe

- [x] 1.1 `spikes/materials/probe_custom_material.py`: a library outside
  and inside the configured folders, an edit while SolidWorks runs, the
  mass read back.

## 2. Build

- [x] 2.1 `material_library.py` and the real adapter; every layer and the
  mock; `set_material`/`remove_material` trust the read-back. Verify:
  unit tests at 100 %.
- [x] 2.2 The tools, levels, hints, classifier rules, tool counts
  (360 → 362). Verify: tool tests.
- [x] 2.3 Live test (`tests/live/test_live_sw_create_material.py`).
  Verify: passing live.

## 3. Close-out

- [x] 3.1 Docs, the skill, pitfalls, API coverage.
- [x] 3.2 Archive the change and sync the specs.
