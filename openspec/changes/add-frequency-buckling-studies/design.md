# Design

## Context

The simulation tools (phases 2 and 3) build, solve and read linear static
studies on parts, with solid, beam or mixed bodies. In
`adapters/solidworks/simulation.py`:
- `create_study` validates `study_type` against `STUDY_TYPES = ("static",)`
  and always calls `CreateNewStudy3(name, 0, 0, err)`;
- `run_study` refuses a study without a material, a fixture or a load
  (`missing_for_run`), meshes it with the defaults when needed, and runs
  `RunAnalysis`;
- `get_study_results` reads displacements, von Mises, the factor of safety
  and reactions, plus beam stresses on a study with beams;
- `list_studies` already names a study's type from `ICWStudy.AnalysisType`
  (`ANALYSIS_TYPES`: 0 static, 1 frequency, 2 buckling, 3 thermal).

The Simulation type library (`cosworks.tlb`, read 2026-12-02) has what the
two new study types need:

| Need | Member |
| --- | --- |
| Create | `CreateNewStudy3(name, AnalysisType, MeshType, err)`: 1 frequency, 2 buckling (`swsAnalysisStudyType_e`) |
| Frequency options | `ICWStudy.FrequencyStudyOptions`: `NoOfFrequencies`, `Options` (`swsFrequencyStudyOption_e`: 0 number of frequencies, 1 upper bound), `UpperBoundFrequency`, `UseSoftSpring`, `SolverType` |
| Buckling options | `ICWStudy.BucklingStudyOptions`: `BucklingModes`, `UseSoftSpring`, `SolverType` |
| Frequencies | `ICWResults.GetResonantFrequencies(err)` |
| Mass participation | `ICWResults.GetMassParticipation(err)` |
| Load factors | `ICWResults.GetBucklingLoadFactors(err)` |
| Mode shapes | `GetMinMaxDisplacement(component, step = mode, ...)` (`swsFrequencyBucklingResultDisplacementComponentTypes_e`); not used here |

The return shapes of the three result calls, and their units, are not
documented in the type library. The probe (task 1.1) settles them before
any tool is built.

## Goals / Non-Goals

**Goals:**
- Frequency and buckling studies on parts through the existing tools, with
  a mode count, solid, beam or mixed bodies, and results an agent can check
  against a hand formula.
- The same setup rules and error boundary as static studies, so an agent's
  workflow changes only in `study_type` and in what it reads back.

**Non-Goals:**
- Free (unsupported) frequency studies, soft springs, and frequency ranges
  by upper bound.
- The in-plane effect (loads changing natural frequencies) and pre-stressed
  frequency studies.
- Mode shape plots, per-mode displacement and animation.
- Assemblies, thermal, nonlinear, dynamic and fatigue studies.

## Decisions

### D1. Extend create_study; no new tools

`study_type` gains `frequency` and `buckling`, and `create_study` gains
`modes`. The options are set once, at creation, through
`FrequencyStudyOptions` (`Options = 0`, `NoOfFrequencies = modes`) or
`BucklingStudyOptions` (`BucklingModes = modes`), then read back for the
reply. To change the mode count, an agent creates another study.

Alternative considered: a `set_study_options` tool. It would be the only
way to change modes after setup, but it adds a tool agents must discover
for a value they always know at creation. If later phases add options
(thermal, nonlinear), that tool can come then.

Defaults follow SOLIDWORKS: 5 frequencies, 1 buckling mode. `modes` must be
1 to 50: more than that is rarely meaningful for a part and slows the
solve.

### D2. Loads pre-stress a frequency study (revised after the probe)

Planned: refuse loads on a frequency study, assuming SOLIDWORKS ignores
them. The probe showed the opposite: 1000 N of compression on the bar
lowered f₁ from 104.80 to 103.67 Hz, against f₁ √(1 − P/P꜀ᵣ) = 103.58 Hz.
SOLIDWORKS 2025 includes the load's stress stiffening. Loads are therefore
accepted on frequency studies, optional, and the load tools' reply says the
load pre-stresses the study. A frequency study needs no load to run.

### D2b. set_study_material keeps the study's type

`set_study_material` re-creates an empty study (`recreate`, so that it
inherits the part's material) with `CreateNewStudy3(name, 0, 0)`. Found in
the probe: a frequency study came back static, and its "frequency" solve
was a static one. `recreate` must pass the study's `AnalysisType` and
re-apply its mode count, as it already carries the adaptive method.

### D3. Both types need a fixture

A frequency study without fixtures has rigid-body modes at about 0 Hz, and
SOLIDWORKS may ask for soft springs in a modal box that blocks
`RunAnalysis` (pitfall #54 shows how such boxes hang the server). Free
studies are a non-goal, so `run_study` keeps requiring a fixture. A
buckling study also needs a load, as a static one does.

### D4. Result payloads by study type

`get_study_results` branches on `AnalysisType`:
- frequency: `modes` (`mode`, `frequency_hz`, `angular_rad_s`, `period_s`,
  `mass_participation`), `cumulative_mass_participation`, `mesh`;
- buckling: `modes` (`mode`, `load_factor`), `critical_load_factor`,
  `mesh`;
- static: unchanged.

Every payload carries `study_type`. Displacements are left out of the
modal results because mode shapes are normalized: their size means
nothing on its own. The three frequency units are all derived from the one
SOLIDWORKS reports, so they always agree.

`critical_load_factor` is the lowest positive factor. A negative factor
means buckling under the reversed loads; it is reported as SOLIDWORKS gives
it, and the message says what it means.

### D5. Code layout

The pure helpers (`normalize_modes`, `frequency_payload`,
`buckling_payload`, `critical_load_factor`) and a
`SolidWorksSimulationModesMixin` go in a new
`adapters/solidworks/simulation_modes.py`, as the beam code went in
`simulation_beams.py`. `simulation.py` keeps the shared flow and calls into
it. `STUDY_TYPES` becomes `("static", "frequency", "buckling")` and
`CreateNewStudy3` receives the matching analysis type.

### D6. Beams in the new studies

`set_study_beams` accepts frequency and buckling studies. Joints are
recalculated before meshing exactly as for static studies (pitfall #54).
Beam results (`beam_stress_mpa`) stay static-only: a modal study has no
stress to report.

### D7. The mock

The mock creates both types with the same validation and errors. Its
results are deterministic: for frequency, mode n at n² × a base frequency
from its canned block's bending estimate; for buckling, factors from an
Euler estimate of the canned block divided by the applied load. They are
not engineering results, as for the static mock.

## Risks / Trade-offs

- **Modal solver boxes.** None seen in the probe's cases (tension-only
  buckling, no-load buckling). Free frequency studies, the likeliest to ask
  for soft springs, stay out of reach (D3).
- **Mesh sensitivity.** The default high-quality mesh was within 0.1 % on
  the 20 x 20 x 400 mm bar for both types; thinner walls may need a finer
  `element_size_mm`, and the skill says to check against a hand value.
- **Blocks on beams.** The solid blocks that support beams add stiffness
  and mass. The beam scenarios allow 5 %, as the static ones do.

## Migration Plan

Additive. Static studies and existing tool calls behave as before; the
`study_type` default stays `static`. Rollback is reverting the change.

## Open Questions

All settled by the probe (task 1.1,
`spikes/simulation/probe_frequency_buckling.py`, SOLIDWORKS 2025,
2026-12-02), each case in its own process:
1. **Creation and options.** `CreateNewStudy3` with types 1 and 2 (mesh
   type 0) creates the studies. Defaults: `NoOfFrequencies` 5, `Options` 0,
   `BucklingModes` 1. Set values read back (4 and 3). `AnalysisType` reads
   1 or 2 through `GetStudy` too, until `set_study_material` re-creates the
   study as static (D2b).
2. **Result shapes**, all flat tuples:
   - `GetResonantFrequencies(err)`: four values per mode, (mode, rad/s, Hz,
     period s). Bar: 104.803 Hz against 104.77 Hz (+0.03 %); modes 3-4
     649.3 Hz against the second bending mode's 656.6 Hz.
   - `GetMassParticipation(err)`: four per mode, (mode, x, y, z) fractions.
   - `GetBucklingLoadFactors(err)`: two per mode, (mode, factor). Bar:
     43.190 against 43.18 (+0.02 %).
   - Each returns None on the other study type; `GetMaximumAvailableSteps`
     is the mode count.
3. **No modal box.** Buckling under tension solves (2.1 s) with negative
   factors (-43.19). Buckling without a load returns 30 (InvalidLBC) at
   once.
4. **Beams.** Both solve with a pipe beam on solid blocks after the joint
   step: beam column factor 29.17 against 29.71 (-1.8 %); beam cantilever
   f₁ 20.30 against 20.41 Hz (-0.5 %). A normal force on the tip block's
   face failed with err 16; along `Right Plane` it worked.
5. **Loads on a frequency study** are accepted and used (D2, revised).
