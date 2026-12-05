# Tasks

Built in phases like `add-configurations-equations`: probe live; build the
adapter and every layer; unit tests at 100 % coverage with no pragmas; live
tests; push, PR, CI, merge.

Probes run in process through the adapter, one case per process, on scratch
parts closed without saving. Never switch git branches while a live test
runs. A hang or a modal box (Excel may open one): stop and ask the user to
read it out; ping SOLIDWORKS with a 30 s limit before blaming code
(`CLAUDE.md` runbook #14).

The probe part: a 60 x 40 x 10 mm block (depth `D1@Boss-Extrude1`).

## 1. Probe (no tools yet)

- [x] 1.1 Probe, `spikes/design_tables/probe_design_tables.py`:
  - `new`: `InsertFamilyTableNew`; `GetDesignTable`; `Attach`; the row and
    column counts and every header and cell; `Detach`; whether Excel stays
    open and `CloseFamilyTable` is needed;
  - `fill`: `SetEntryText` for three rows (`Short` 10, `Medium` 20, `Long`
    30) on `D1@Boss-Extrude1`, `UpdateTable` / `UpdateModel`; the
    configurations made and each one's depth and volume;
  - `excel`: a workbook written through Excel in the design table layout,
    `InsertFamilyTableOpen`; the same checks;
  - `edit`: a changed cell and an added row; `UpdateModel`; what a bad
    parameter name and a non-number do;
  - `delete`: `DeleteDesignTable`; the configurations and values after.

  Verify: findings in `design.md` and `docs/agents/com-api-pitfalls.md`; D4
  and the spec amended where a finding changes them.

## 2. Phase A: the four tools

- [x] 2.1 Pure helpers in `adapters/solidworks/design_tables.py`: input
  checks, the sheet layout, the table read-back, messages. Verify: unit
  tests at 100 %.
- [x] 2.2 Every layer and the real adapter; the mock table. Verify: base,
  wrapper, mock and fake-COM tests.
- [x] 2.3 Tools in `tools/design_tables.py`; `manage_design_table` removed;
  support levels, hints, classifier rules, tool counts (280 → 283). Verify:
  tool tests.
- [x] 2.4 Live tests (`tests/live/test_live_sw_design_tables.py`): three
  lengths (24 000, 48 000, 72 000 mm3), an unknown dimension refused, `Long`
  edited to 40 and `XL` added, the table deleted with the values kept.
  Verify: passing live.

## 3. Phase B: docs and close-out

- [x] 3.1 Docs: the configurations catalog page, tool counts, API coverage,
  pitfalls, `SKILL.md` (a line under Variants) and
  `references/configurations.md`. Verify: `mkdocs build --strict`, the
  tool-count check and the skill tests.
- [x] 3.2 Commit the probe; archive the change and sync the specs. Verify:
  `openspec/specs/tools/design-tables/spec.md` exists and the usage-skill
  spec carries the change.
