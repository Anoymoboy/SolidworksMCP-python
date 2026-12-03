# Proposal

## Why

The simulation tools solve linear static studies only. Two more questions
come up on most structural parts and frames, and the simulation benchmark asks
both:
- **What are its natural frequencies?** Will it resonate with a motor or a
  fan? That is a frequency (modal) study.
- **At what load does it buckle?** A slender column or a thin wall can fail
  long before its stress reaches yield. That is a buckling study, which
  reports a load factor: the applied loads times the factor is the buckling
  load.

Both reuse almost everything the static tools already do: material,
fixtures, loads (buckling), meshing, and beam and mixed studies. What is new
is the study type, a mode count, and the results: frequencies per mode
instead of stresses, and load factors per mode.

The Simulation type library (`cosworks.tlb`, read 2026-12-02) has every
piece:
- `CreateNewStudy3` takes the analysis type: 1 frequency, 2 buckling
  (`swsAnalysisStudyType_e`);
- `ICWStudy.FrequencyStudyOptions` (`NoOfFrequencies`, `Options`,
  `UpperBoundFrequency`, `UseSoftSpring`) and `BucklingStudyOptions`
  (`BucklingModes`);
- `ICWResults.GetResonantFrequencies`, `GetMassParticipation` and
  `GetBucklingLoadFactors`.

`create_study` already takes a `study_type`, but accepts only `static`, and
`list_studies` already names frequency and buckling studies it finds.

No GitHub issue; this is phase 4 of the simulation roadmap in this fork,
after `list_faces` (phase 1), the static tools (phase 2) and beams and
frames (phase 3).

## What Changes

- **Study types.** `create_study` accepts `study_type: "frequency"` and
  `"buckling"`, with an optional `modes`: the number of modes to find
  (default 5 for frequency, 1 for buckling, as SOLIDWORKS defaults). The
  reply reads the mode count back. `adaptive` stays static-only.
- **Setup.** The existing tools work on the new studies:
  `set_study_material` (which must keep the study's type: today it
  re-creates an empty study as static), `add_fixture`, `add_load`,
  `add_remote_load`, `add_gravity`, `mesh_study`, `set_study_beams`. A load
  on a frequency study is optional and pre-stresses it (compression lowers
  the frequencies); the reply says so.
- **Run.** `run_study` needs a material and a fixture on both types, and a
  load on a buckling study, as it already does for static ones. A frequency
  study needs no load.
- **Results.** `get_study_results` on a solved study of the new types
  returns, in place of displacements and stresses:
  - frequency: `modes`, each with `mode`, `frequency_hz`, `angular_rad_s`,
    `period_s` and its mass participation in X, Y and Z, plus the
    cumulative participation;
  - buckling: `modes`, each with `mode` and `load_factor`, plus
    `critical_load_factor` (the lowest positive factor) and a message that
    the buckling load is the applied loads times that factor. A negative
    factor means buckling under the reversed loads, and is reported as
    such.
- **Listing.** `list_studies` gives `modes` on frequency and buckling
  studies.
- **Guidance.** The usage skill gains the frequency and buckling workflows
  with their hand checks, and the simulation catalog page documents them.

Not in this change: free (unsupported) frequency studies and soft springs,
frequency ranges by upper bound, mode shape plots and per-mode displacement, assemblies, thermal and
nonlinear studies.

No breaking changes: a static study behaves exactly as today, and
`study_type` keeps its `static` default.

## Capabilities

### New Capabilities
- `tools/frequency-buckling-simulation`: frequency and buckling studies on
  parts (solid, beam or mixed): mode counts, the setup rules for each type,
  and their results.

### Modified Capabilities
- `tools/static-simulation`: `create_study` accepts the new study types and
  `modes`; `run_study`'s rule on loads depends on the type;
  `get_study_results` scopes its displacement and stress payload to static
  studies.
- `tools/beam-simulation`: `set_study_beams` and beam loads accept
  frequency and buckling studies, not only static ones.
- `agents/usage-skill`: the cross-tool requirement adds the frequency and
  buckling workflows.

## Impact

- **Touches COM/adapter code.** `create_study` gains a `modes` parameter on
  the base adapter interface, the circuit-breaker and connection-pool
  wrappers, the mock adapter and the real adapter. The real side sets the
  study options and reads the new results in
  `adapters/solidworks/simulation.py` (or a new
  `simulation_modes.py` mixin, as `simulation_beams.py` was for beams). All
  calls follow the phase 0 marshalling rules (ByRef `VARIANT`s, flagged
  zero-argument methods) and stay on the connect thread through
  `_handle_com_operation`.
- Tools: `tools/simulation.py` (`CreateStudyInput.modes`, messages for the
  new results), `tool_hints.py`, `error_classifier.py` (the new
  invalid-input messages). No new tools.
- Docs: `docs/user-guide/tool-catalog/simulation.md`, the API coverage page
  (2.19), the pitfalls catalogue, and the usage skill.
- Tests: unit tests on the mock and on fake COM objects, plus live tests
  checked against hand formulas: a cantilever bar's first natural frequency
  and a column's Euler buckling load, on a solid bar and on a beam.
