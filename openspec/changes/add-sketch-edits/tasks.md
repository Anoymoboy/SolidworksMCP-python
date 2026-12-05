# Tasks

Built like `add-configurations-equations`: probe live; build every layer;
unit tests at 100 % coverage with no pragmas; live tests; push, PR, CI,
merge. Probes run in process, one case per process, on scratch parts closed
without saving, each with a time limit; a hang or a modal box stops the
work (ping SOLIDWORKS first, `CLAUDE.md` runbook #14).

## 1. Probe

- [ ] 1.1 `spikes/sketch_edits/probe_sketch_edits.py`: `trim` (a cross;
  `SketchTrim(0, ...)` with and without the entity selected, sketch vs model
  coordinates; what is left), `corner` (two short lines; `SketchTrim(1, ...)`),
  `extend` (`SketchExtend`), `convert` (`SketchUseEdge3` on a selected face
  and on edges), and reading the open sketch back. Verify: findings in
  `design.md` and the pitfalls catalogue; the spec amended where needed.

## 2. Build

- [ ] 2.1 Pure helpers in `adapters/solidworks/sketch_edits.py`: inputs,
  segment description, ID matching, messages. Verify: unit tests at 100 %.
- [ ] 2.2 Every layer, the real adapter and the mock. Verify: base,
  wrapper, mock and fake-COM tests.
- [ ] 2.3 Tools in `tools/sketching.py`; support levels, hints, classifier
  rules, tool counts (259 → 262). Verify: tool tests.
- [ ] 2.4 Live tests (`tests/live/test_live_sw_sketch_edits.py`): the cross
  trimmed (30 and 40 mm), a corner closed and extruded (hand volume), an
  extended line, a face outline converted and extruded (12 000 mm3), a bad
  ID refused. Verify: passing live.

## 3. Close-out

- [ ] 3.1 Docs: the sketching catalog page, tool counts, API coverage,
  pitfalls, `SKILL.md`. Verify: `mkdocs build --strict`, the tool-count
  check, the skill tests.
- [ ] 3.2 Commit the probe; archive the change and sync the specs.
