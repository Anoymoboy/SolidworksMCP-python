# Tasks

Built in phases like `complete-sheet-metal-topics`. Each phase follows the
same steps:
1. Probe live.
2. Build the adapter and wire every layer.
3. Write unit tests at 100 % coverage, with no pragmas.
4. Run the live tests.
5. Record demo GIFs.
6. Get the user's approval.
7. Push, open a PR on the fork, wait for CI, merge.

Probes run in process through `PyWin32Adapter._sim`, never as separate COM
clients. Never delete a study with fixtures (`DeleteStudy` hangs); close the
scratch part without saving instead.

## 1. Probe the open calls (no tools yet)

- [ ] 1.1 Probe script `spikes/simulation/probe_beam_benchmarks.py`.
  - Setup: a 1000 mm cantilever, built by `add_structural_member` from a
    standard profile, in Plain Carbon Steel.
  - Per-length force: the `per_length` flag, `ForceBeginEdit` + `Unit`, a
    value / 1000, and the non-uniform flags, each read from the summed
    reaction.
  - Tip-force deflection compared with P·L³/(3EI), and a uniform load
    compared with w·L⁴/(8EI).
  - The `GetBeamMinMaxStress` components (0-3) matched to axial, bending 1,
    bending 2, torsion and upper bound, using M·c/I and a pure axial load.
  - Whether `CWJointGroup` lists joints (positions, entities) without
    `SelectByID2`.
  - 10 consecutive in-process `SIMELEMENT` picks, checked for an
    interactive mode left behind.
  - Whether `CWBeamBody` names its body.
  - Verify: findings in `design.md` and `docs/agents/com-api-pitfalls.md`;
    D3/D4/D5 settled and the spec amended before group 2.

## 2. Phase A: beams and joints

- [ ] 2.1 Pure helpers in `adapters/solidworks/simulation_beams.py`:
  - validation (`bodies`, `element`, section values, `joints` items);
  - nearest-joint matching within 1 mm;
  - unit conversion (m⁴ ↔ mm⁴);
  - the beam and joint payload builders.

  Verify: unit tests at 100 %.
- [ ] 2.2 `base.py`: `set_study_beams` and `list_beam_joints`, each with a
  documented payload and a "not implemented" default. Pass-throughs in
  `circuit_breaker.py` and `connection_pool.py`. Verify: base and wrapper
  tests.
- [ ] 2.2m Mock adapter: beams and joints per study (a deterministic joint
  set from the canned frame), with the same validation and errors. Verify:
  mock tests.
- [ ] 2.3 `SolidWorksSimulationBeamMixin.set_study_beams` (convert, edit
  type and section values, recalculate joints, record the conversion order)
  and `list_beam_joints`, composed into `PyWin32Adapter`. Verify: fake-COM
  unit tests, including a repeated call that converts nothing again and an
  unknown body that converts nothing.
- [ ] 2.4 Tools `set_study_beams` and `list_beam_joints` in
  `tools/simulation.py`, plus hints (`list_beam_joints` is read-only),
  support levels (experimental) and the description suite. Verify: tool
  tests on the mock.
- [ ] 2.5 Live test `tests/live/test_live_sw_beam_simulation.py`: a
  three-member frame reads back three beams and its joints; a member set as
  a truss reads back as truss; the section values read back. Demo GIF and
  merge.

## 3. Phase B: joint fixtures, beam and joint loads, gravity

- [ ] 3.1 `add_fixture` with `joints`; `add_load` with `joints` or `beams`
  and `per_length` (the D4 route the probe chose); `applied_total_n` in the
  reply. Validation of `faces` vs `joints` vs `beams`. Verify: pure-helper
  and fake-COM tests, including the exact `AddRestraint`/`AddForce3`
  arguments and nothing added on a bad joint.
- [ ] 3.1m Mock adapter: the same arguments, errors and `applied_total_n`.
  Verify: mock tests.
- [ ] 3.2 `add_gravity` in base, wrappers and the real adapter (one per
  study; a second call edits it). Verify: fake-COM and wrapper tests.
- [ ] 3.2m Mock adapter `add_gravity`. Verify: mock tests.
- [ ] 3.3 `error_classifier.py` patterns for the beam/joint misuse errors
  (`invalid_input`). Verify: classifier tests.
- [ ] 3.4 Live tests:
  - a cantilever fixed at a joint, with 1000 N at the tip joint, within 2 %
    of P·L³/(3EI);
  - 2000 N/m along the beam: a reaction of 2000 N within 0.5 %, and a
    deflection within 2 % of w·L⁴/(8EI);
  - a joint that is too far away is refused;
  - gravity alone gives a reaction of m·g.

  Demo GIFs and merge.

## 4. Phase C: beam results and listing

- [ ] 4.1 `get_study_results` on a beam mesh: `beam_stress_mpa` (the
  components the probe matched), with no `von_mises_mpa` or factor of
  safety; a mixed study gets both sets. `list_studies`: `beam`/`mixed`,
  `beam_count`, `joint_count`. Verify: fake-COM tests; the solid-study
  payload unchanged (existing tests pass untouched).
- [ ] 4.1m Mock adapter: beam results and listing. Verify: mock tests.
- [ ] 4.2 Live tests:
  - the tip-loaded cantilever's upper-bound stress within 3 % of M·c/I;
  - a two-bar truss's axial stresses within 1 % of statics.

  Demo GIF and merge.

## 5. Phase D: docs, benchmark frame and close-out

- [ ] 5.1 Docs:
  - `docs/user-guide/tool-catalog/simulation.md` (new tools and fields, a
    frame example);
  - tool counts (`check_tool_docs_consistency.py --fix`);
  - API coverage 2.19;
  - pitfalls;
  - `SKILL.md` and its simulation reference (the frame workflow).

  Verify: `mkdocs build --strict` and the skill tests.
- [ ] 5.2 Benchmark reproduction: "Beam frame 2" (simulation benchmark) set up entirely
  through the tools on a copy of the part, with:
  - the cable as a truss;
  - A and B fixed at joints;
  - 3400 N on beam 3, 500 N/m on beam 2 and 250 N at joint C;
  - gravity.

  Record the result next to the file's own study (75.35 mm) and the 2D
  estimate (35.8 mm). Explain any gap; it is not the pass mark. Verify: a
  live test gated on `SOLIDWORKS_MCP_BEAM_FRAME_PART`.
- [ ] 5.3 Commit the useful spikes (the probe, `spike_beam_adapter.py`) and
  delete the throwaway ones. Archive the change and sync the specs. Verify:
  `openspec/specs/tools/beam-simulation/spec.md` exists and the usage-skill
  spec carries the frame workflow.
