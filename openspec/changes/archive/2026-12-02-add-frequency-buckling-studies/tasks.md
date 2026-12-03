# Tasks

Built in phases like `add-beam-simulation`. Each phase follows the same
steps:
1. Probe live.
2. Build the adapter and wire every layer.
3. Write unit tests at 100 % coverage, with no pragmas.
4. Run the live tests.
5. Get the user's approval through live demos.
6. Push, open a PR, wait for CI, merge.

Probes run in process through `PyWin32Adapter._sim`, never as separate COM
clients. Never delete a study with fixtures (`DeleteStudy` hangs); close the
scratch part without saving instead. A solve that shows a modal box or makes
no progress for a few minutes: stop, and ask the user to answer or cancel it
in SOLIDWORKS.

## 1. Probe the open calls (no tools yet)

- [x] 1.1 Probe, `spikes/simulation/probe_frequency_buckling.py`, on a
  20 x 20 x 400 mm Plain Carbon Steel bar built by the existing tools, one
  end face fixed:
  - `CreateNewStudy3` with types 1 and 2; set and read back
    `NoOfFrequencies` / `Options` and `BucklingModes`;
  - frequency, 4 modes: what `GetResonantFrequencies` and
    `GetMassParticipation` return, against f₁ = 104.8 Hz;
  - buckling, 1000 N compressive normal force on the free end: what
    `GetBucklingLoadFactors` returns, against 43.18;
  - buckling with no load, and under 1000 N tension: the `RunAnalysis`
    code, and whether a modal box opens;
  - `AddForce3` on the frequency study: accepted or refused;
  - the beam column and the beam cantilever of the spec (1500 mm 1.5 sch 40
    pipe on a plate, joints recalculated): do both solve?

  Verify: findings in `design.md` (open questions 1-5) and
  `docs/agents/com-api-pitfalls.md`; the spec amended where a finding
  changes it, before group 2.

  Found (2026-12-02, one case per process): every case solved, none opened
  a modal box; bar f₁ +0.03 %, bar Euler factor +0.02 %, beam column
  -1.8 %, beam cantilever f₁ -0.5 %. Two plan changes: loads pre-stress a
  frequency study (D2 revised: accepted, not refused), and
  `set_study_material` re-created a new frequency study as static (D2b).
  Details in `design.md`, open questions.

## 2. Phase A: study types and setup rules

- [x] 2.1 Pure helpers in `adapters/solidworks/simulation_modes.py`:
  `normalize_modes` (1-50, defaults by type, refused on static) and the
  study-type rules (`adaptive` static-only).
  `STUDY_TYPES` gains `frequency` and `buckling`; `missing_for_run` takes
  the study type (no load needed on frequency). Verify: unit tests at 100 %.
- [x] 2.2 `base.py`: `create_study` gains `modes`, documented. Pass-throughs
  in `circuit_breaker.py` and `connection_pool.py`. Verify: base and
  wrapper tests.
- [x] 2.2m Mock adapter: frequency and buckling studies with `modes`, the
  same validation and errors, `set_study_material` keeping the type and
  modes, `run_study`'s load rule by type, the pre-stress note on loads, `list_studies` with `modes`. Verify: mock tests.
- [x] 2.3 Real adapter: `create_study` passes the analysis type, sets and
  reads back the mode count; `recreate` (used by `set_study_material`)
  keeps the analysis type and mode count; the load tools note pre-stress
  on a frequency study; `run_study`'s load rule by type; `set_study_beams` accepts the new types;
  `list_studies` reports `modes`. Verify: fake-COM unit tests.
- [x] 2.4 Tools: `CreateStudyInput.modes` and its description; messages;
  `tool_hints.py`; `error_classifier.py` rules for the new invalid-input
  messages. Verify: tool and classifier tests.
- [x] 2.5 Live test `tests/live/test_live_sw_frequency_buckling.py`: both
  types created with a mode count that reads back, and still so after
  `set_study_material`; a load on a frequency study noted as pre-stress; a
  buckling study without a load refused by `run_study`.
  Verify: passing live, then the user's demo sign-off.

## 3. Phase B: results

- [x] 3.1 Pure payload builders in `simulation_modes.py`:
  `frequency_payload` (Hz, rad/s, period, mass participation and its
  cumulative sum) and `buckling_payload` (`critical_load_factor`, negative
  factors). Verify: unit tests at 100 %.
- [x] 3.1m Mock adapter: deterministic frequency and buckling results (D7)
  in those shapes. Verify: mock tests, including the spec's mock workflow
  scenario.
- [x] 3.2 Real adapter: `get_study_results` branches on `AnalysisType` and
  reads `GetResonantFrequencies`, `GetMassParticipation` and
  `GetBucklingLoadFactors`; every payload carries `study_type`. Verify:
  fake-COM unit tests.
- [x] 3.3 Tools: result messages (first frequency in Hz; buckling load =
  applied loads × factor; the negative-factor note). Verify: tool tests.
- [x] 3.4 Live tests against hand formulas: the solid bar's first two
  frequencies (104.8 Hz, 3 %), its Euler factor (43.18, 3 %), the tension
  case (negative factors), and the pre-stressed frequency (103.6 Hz, 1 %). Verify: passing live, then the user's
  demo sign-off.

## 4. Phase C: beams

- [x] 4.1 Live tests: the beam column's Euler factor (29.7, 5 %) and the
  beam cantilever's first frequency (20.4 Hz, 5 %), through the tools only.
  Fix what they show (joints, beam treatment on the new types). Verify:
  passing live, then the user's demo sign-off.

## 5. Phase D: docs and close-out

- [x] 5.1 Docs:
  - `docs/user-guide/tool-catalog/simulation.md` (study types, `modes`, the
    results, a frequency and a buckling example, the limits);
  - API coverage 2.19;
  - pitfalls (the probe's findings);
  - `SKILL.md` and its simulation reference (both workflows, the hand
    checks).

  Verify: `mkdocs build --strict`, the tool-count check and the skill
  tests.
- [x] 5.2 Commit the useful probe and delete throwaway spikes. Archive the
  change and sync the specs. Verify:
  `openspec/specs/tools/frequency-buckling-simulation/spec.md` exists, and
  the static, beam and usage-skill specs carry the changes.
