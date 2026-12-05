# Tasks

Built in phases like `add-simulation-setup-controls`. Each phase follows the
same steps:
1. Probe live.
2. Build the adapter and wire every layer.
3. Write unit tests at 100 % coverage, with no pragmas.
4. Run the live tests.
5. Get the user's approval through live demos.
6. Push, open a PR, wait for CI, merge.

Probes run in process through the adapter, one case per process, on scratch
parts closed without saving. Never select a simulation element; never switch
git branches while a live test runs. A call that hangs or a modal box: stop
and ask the user to read it out. A solve or build that never returns,
followed by `NewDocument` failing, means SOLIDWORKS needs a restart (pitfall
#57).

## 1. Probe the calls (no tools yet)

- [x] 1.1 Probe, `spikes/features/probe_part_features.py`, on blocks built
  with the existing tools:
  - `shell`: a 50 x 40 x 30 block, top face selected (mark 0 and 1),
    `InsertFeatureShell(0.002, False)` and `True`; the feature count and
    volume after;
  - `draft`: a 40 x 40 x 20 block, bottom face as the neutral face and the
    four sides as draft faces (marks 1 and 2), `InsertMultiFaceDraft` with
    `PropType` 0 and 1 and `FlipDir` both ways; volume against the frustum;
  - `rib`: an L of two plates, a line across the inside corner on the
    mid-plane, `InsertRib` both sides and one side, `ReferenceEdgeIndex` 0,
    both material directions; volume against the triangle;
  - `pattern`: a plate with a cut hole and one with a boss, an edge, an
    axis and a plane as `DName1`, one and two directions; volume against
    the seed count;
  - `hole`: a block's top face, `HoleWizard5` simple, counterbore,
    countersink and tapped in ISO and ANSI, the index values, the size
    string, the depth values, a second position through the position
    sketch, and the cosmetic thread of a tapped hole; dimensions read back;
  - `thread`: `InsertCosmeticThread3` on a shaft end edge and a hole rim;
    the callout read back;
  - `combine`: two overlapping blocks (merge off), `InsertCombineFeature`
    with each operation code; body count and volume;
  - `split`: a block across the Right Plane, `PreSplitBody` /
    `PostSplitBody2` with empty origins and paths; body count and volumes.

  Verify: findings in `design.md` (open questions 1-5) and
  `docs/agents/com-api-pitfalls.md`; the spec amended where a finding
  changes it, before group 2.

## 2. Phase A: shell, draft and rib

- [x] 2.1 Pure helpers in `adapters/solidworks/part_features.py`:
  thickness, angle and direction validation, the "changed nothing" check,
  messages. Verify: unit tests at 100 %.
- [x] 2.2 Every layer: `add_shell`, `add_draft`, `add_rib` on base,
  wrappers and mock (canned volumes). Verify: base, wrapper and mock tests.
- [x] 2.3 Real adapter: selections, the calls, read-back names, measured
  change, deleting an empty feature. Verify: fake-COM unit tests.
- [x] 2.4 Tools in `tools/part_features.py`: inputs, messages, support
  levels, hints, classifier rules, tool counts. Verify: tool tests.
- [ ] 2.5 Live tests (`tests/live/test_live_sw_part_features.py`): the open
  box (0.5 %), the drafted block (0.5 %), the corner rib (2 %), a too-thick
  shell refused. Verify: passing live, then the user's sign-off.

## 3. Phase B: linear patterns

- [x] 3.1 Helpers: direction parsing (edge point, axis or plane name),
  counts and spacings. Verify: unit tests at 100 %.
- [x] 3.2 Every layer and the real adapter: `pattern_linear` in one and two
  directions. Verify: base, wrapper, mock and fake-COM tests.
- [x] 3.3 Tool, support level, hints, classifier rules, tool counts.
  Verify: tool tests.
- [ ] 3.4 Live tests: the row of holes (0.5 %), the grid, a pattern of an
  unknown feature refused. Verify: passing live, then the user's sign-off.

## 4. Phase C: holes and cosmetic threads

- [ ] 4.0 Probe more than one position per Hole Wizard hole (the hole's
  position sketch) and ANSI sizes; record the result in `design.md`.
- [ ] 4.1 Helpers: the hole type, standard and size tables from the probe,
  end conditions, positions on the face. Verify: unit tests at 100 %.
- [ ] 4.2 Every layer and the real adapter: `add_hole` (several
  positions, read-back dimensions) and `add_cosmetic_thread`. Verify: base,
  wrapper, mock and fake-COM tests.
- [ ] 4.3 Tools, support levels, hints, classifier rules, tool counts.
  Verify: tool tests.
- [ ] 4.4 Live tests: the through hole (0.5 %), two tapped M6 holes (1 %,
  with cosmetic threads), the M20 thread on a shaft (volume unchanged), an
  unknown size refused. Verify: passing live, then the user's sign-off.

## 5. Phase D: combining and splitting bodies

- [ ] 5.1 Helpers: operations, body points, the pieces' payload. Verify:
  unit tests at 100 %.
- [ ] 5.2 Every layer and the real adapter: `combine_bodies` and
  `split_body`. Verify: base, wrapper, mock and fake-COM tests.
- [ ] 5.3 Tools, support levels, hints, classifier rules, tool counts.
  Verify: tool tests.
- [ ] 5.4 Live tests: the overlapping blocks added, subtracted and
  intersected, the block halved by the Right Plane. Verify: passing live,
  then the user's sign-off.

## 6. Phase E: docs and close-out

- [ ] 6.1 Docs: the modeling catalog (or a new part-features page), tool
  counts, API coverage (bring the stale rows up to date too), pitfalls,
  `SKILL.md` and its references. Verify: `mkdocs build --strict`, the
  tool-count check and the skill tests.
- [ ] 6.2 Commit the probe; archive the change and sync the specs. Verify:
  `openspec/specs/tools/part-features/spec.md` exists, and the usage-skill
  spec carries the change.
