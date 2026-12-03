# Tasks

Built in phases like `complete-sheet-metal-topics`. Each phase follows the
same steps:
1. Probe live.
2. Build the adapter and wire every layer.
3. Write unit tests at 100 % coverage, with no pragmas.
4. Run the live tests.
5. Record demo GIFs.
6. Get the user's approval.
7. Push, open a PR, wait for CI, merge.

Probes run in process through `PyWin32Adapter._sim`, never as separate COM
clients. Never delete a study with fixtures (`DeleteStudy` hangs); close the
scratch part without saving instead. Never select a simulation element
(`SelectByID2` SIMELEMENT hangs SOLIDWORKS on weldment members).

## 1. Probe the open calls (no tools yet)

- [x] 1.1 Joint probe, `spikes/simulation/probe_beam_benchmarks.py`
  (`members`, `pick`, `pick --saved`), on a 1000 mm 1.5 sch 40 pipe
  cantilever built by `add_structural_member`, in Plain Carbon Steel.
  Found:
  - a new study already treats the member as a beam;
  - `BeamBodyName` raises when read;
  - no API call returns a joint;
  - `AddRestraint` refuses the beam's end edges (err 16) and the sketch end
    point (err 17);
  - the SIMELEMENT pick hangs, with or without a redraw, and on a saved and
    reopened part.

  Verify: recorded in `design.md`; D3 rescoped to solid supports and the
  spec amended.
- [x] 1.2 Solid-support probe, in the same script, with no selection:
  - Setup: the cantilever plus a 100 × 100 × 10 mm plate under x = 0 and a
    small block on the tip, each extruded with `merge_result: false`.
  - The plate's far face fixed and 1000 N on the tip block's face (both
    through `resolve_faces`): is the beam connected to both (summed reaction
    = 1000 N)? Is the tip deflection within 5 % of P·L³/(3EI)? Try again
    with `IncludeTreatAsJointForClearanceLessThan` if not connected.
  - Per-length force: the `per_length` flag, `ForceBeginEdit` + `Unit`, a
    value / 1000, and the non-uniform total-load flags, each read from the
    summed reaction against w·L.
  - A uniform load compared with w·L⁴/(8EI).
  - The `GetBeamMinMaxStress` components (0-3) checked against M·c/I and a
    pure axial load.
  - Gravity alone: the reaction against the frame's mass × 9.81.
  - `ConvertToSolidBody` on a member, then `ConvertToBeamBody` back.

  Verify: findings in `design.md` and `docs/agents/com-api-pitfalls.md`
  (#54); D3's 5 % target and D4's route settled, or the change re-planned by
  D3's fallback, before group 2.

  Found (2026-12-02, `solid*` cases, `--joints=treat`, `--length=1500`):
  - connected only after the joint step (`CalculateJoints` with
    `IncludeTreatAsJointForClearanceLessThan`); without it, 0 N reaction and
    the solver's modal "Excessive displacements" box blocked the run;
  - reactions within 0.001 %, deflections +2.1 to +4.5 %, bending stress
    within 1 %, axial P/A exact; D3's 5 % holds;
  - the per-length flag applies a total: D4's fallback (N/m × length);
  - gravity is in the plane's axes, third value along the normal;
  - `ConvertToSolidBody` / `ConvertToBeamBody` round trip works.

## 2. Phase A: beams in a study

- [x] 2.1 Pure helpers in `adapters/solidworks/simulation_beams.py`:
  - validation (`bodies`, `element`, section values);
  - unit conversion (m⁴ ↔ mm⁴);
  - the body-treatment payload builder.

  Verify: unit tests at 100 %.
- [x] 2.2 `base.py`: `set_study_beams`, with a documented payload and a "not
  implemented" default. Pass-throughs in `circuit_breaker.py` and
  `connection_pool.py`. Verify: base and wrapper tests.
- [x] 2.2m Mock adapter: body treatments per study, with the same validation
  and errors. Verify: mock tests.
- [x] 2.3 `SolidWorksSimulationBeamMixin.set_study_beams`: convert to beam
  or solid, edit type and section values, record the conversion order;
  composed into `PyWin32Adapter`. Verify: fake-COM unit tests, including a
  repeated call that converts nothing again, a solid plate left solid, and
  an unknown body that changes nothing.
- [x] 2.4 Tool `set_study_beams` in `tools/simulation.py`, plus hints,
  support level (experimental) and the description suite. Verify: tool
  tests on the mock.
- [x] 2.5 Live test `tests/live/test_live_sw_beam_simulation.py`:
  - a three-member frame with a plate reads back three beams and one solid;
  - a member set as a truss reads back as truss;
  - the section values read back.

  Demo GIF and merge.

  Done 2026-12-02: live test passes and the user signed off the live demo
  (demo GIF not recorded). Found on the way:
  - bodies are matched by name, not order: `GetBeamBodyByName(<study body
    name>)` reads a body's treatment without changing it (D2 updated);
  - `ConvertToBeamBody` throws RPC_E_SERVERFAULT once the body's
    `ICWSolidComponent` is released, so the adapter keeps the components
    alive (pitfall #54);
  - pipe defaults: J 257 976 mm⁴, shear factors 0.505629 (the mock uses
    them);
  - the default `bodies: "all"` takes the weldment members (part bodies
    with a `WeldMemberFeat` feature) plus any body already a beam.

## 3. Phase B: solid supports, beam loads, gravity

- [x] 3.1 `add_load` with `beams` and `per_length` (the D4 route the probe
  chose), `applied_total_n` in the reply. `add_fixture` / `add_load` on
  `faces` of a beam refused. Validation of `faces` vs `beams`. Verify:
  pure-helper and fake-COM tests, including the exact `AddForce3` arguments
  and nothing added on a bad beam.
- [x] 3.1m Mock adapter: the same arguments, errors and `applied_total_n`.
  Verify: mock tests.
- [x] 3.2 `add_gravity` in base, wrappers and the real adapter (one per
  study; a second call edits it). Verify: fake-COM and wrapper tests.
- [x] 3.2m Mock adapter `add_gravity`. Verify: mock tests.
- [x] 3.3 `error_classifier.py` patterns for the beam misuse errors
  (`invalid_input`). Verify: classifier tests.
- [x] 3.4 Live tests on the plate-supported cantilever (1500 mm: the
  plate's give is +4.5 % of the tip deflection at 1000 mm, +2.9 % at
  1500 mm, against the 5 % limit):
  - 1000 N on the tip block: reaction 1000 N within 0.5 %, deflection
    within 5 % of P·L³/(3EI);
  - 2000 N/m along the beam: reaction 3000 N within 0.5 %, deflection
    within 5 % of w·L⁴/(8EI);
  - a fixture on a beam's face is refused;
  - gravity alone gives a reaction of m·g, with m the members and blocks.

  Demo GIFs and merge.

  Live 2026-12-02, all passing; the user signed off the live demos (no GIFs
  recorded):
  - tip load: reaction 1000.016 N, sag 42.74 mm vs 41.53 mm (+2.9 %);
  - 2000 N/m: length read 1500.0 mm, 3000 N applied, reaction 3000.013 N,
    sag 47.69 mm vs 46.72 mm (+2.1 %);
  - a fixture on the beam's face: refused, `invalid_input`;
  - gravity: reaction 69.606 N vs 7.0954 kg × 9.81 = 69.606 N; a second
    call replaced it (one load).
  Found on the way (pitfall #54): editing a listed gravity throws, so it is
  deleted and re-added; recalculating joints discards the mesh, so
  `mesh_study` and `run_study` do it before meshing.

## 4. Phase C: beam results and listing

- [x] 4.1 `get_study_results` with beams: `beam_stress_mpa` (components 0-3
  as the probe confirmed); no `von_mises_mpa` or factor of safety on a beams-
  only study; both on a mixed study, von Mises labelled as the solids'.
  `list_studies`: `beam`/`mixed` and `beam_count`. Verify: fake-COM tests;
  the solid-study payload unchanged (existing tests pass untouched).
- [x] 4.1m Mock adapter: beam results and listing. Verify: mock tests.
- [x] 4.2 Live tests:
  - the tip-loaded cantilever's worst-case stress, away from the plate,
    within 3 % of M·c/I;
  - an axial load on the tip block: axial stress within 1 % of P / A.
    (Replaces a two-bar truss: pinned truss ends make it a mechanism out of
    plane, and a block on the apex spins about its pin, so the solver would
    stop on the modal "Excessive displacements" box.)

  Demo GIF and merge.

  Live 2026-12-02, both passing; the user signed off the live demos (no
  GIFs recorded): worst-case
  stress 282.48 MPa vs M·c/I 280.61 MPa (+0.7 %), listed as mixed with one
  beam; axial stress 1.9388 MPa vs P/A 1.9388 MPa.

## 5. Phase D: docs, benchmark frame and close-out

- [x] 5.1 Docs:
  - `docs/user-guide/tool-catalog/simulation.md` (new tools and fields, a
    frame example with blocks);
  - tool counts (`check_tool_docs_consistency.py --fix`);
  - API coverage 2.19;
  - pitfalls (the SIMELEMENT hang);
  - `SKILL.md` and its simulation reference (the frame workflow).

  Verify: `mkdocs build --strict` and the skill tests.
- [x] 5.2 Benchmark approximation: "Beam frame 2" (simulation benchmark) on a copy of the part,
  through the tools only, with:
  - the cable as a slender beam (a truss end does not connect to block A;
    as a truss the solve never finished);
  - solid blocks at A and B, fixed, and at C, taking 250 N;
  - 3400 N on beam 3 and 500 N/m on beam 2;
  - gravity.

  Record the result next to the file's own study (75.35 mm) and the 2D
  estimate (35.8 mm), and explain the gap. It is not the pass mark. Verify:
  a live test gated on `SOLIDWORKS_MCP_BEAM_FRAME_PART`.

  Live 2026-12-02, passing: 78.2 mm (+3.8 % over 75.35 mm, the blocks'
  give), reaction 6212.8 N against 6210.7 N applied; see design.md, open
  question 4.
- [x] 5.3 Commit the useful spikes (the probe, `spike_beam_adapter.py`) and
  delete the throwaway ones. Archive the change and sync the specs. Verify:
  `openspec/specs/tools/beam-simulation/spec.md` exists and the usage-skill
  spec carries the frame workflow.
