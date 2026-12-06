# Proposal

## Why

The static study says whether a part holds once; it does not say how many
times it can be loaded. A shaft, a spring arm or a bracket on a vibrating
machine fails by fatigue at a stress well below yield. Nothing in the server
makes a fatigue study or reads a life in cycles.

The Simulation type library (`cosworks.tlb`, 2025, read 2026-12-06) has
`swsAnalysisStudyTypeFatigue` (7),
`ICWFatigueStudyOptions.AddFatigueEventForConstantAmplitude`,
`ICWFatigueEvent` (cycles, loading type, ratio) and
`ICWResults.GetMinMaxFatigue` (life, damage, load factor).

## What Changes

- **`create_study`** takes `study_type` `'fatigue'` (constant amplitude).
- **`add_fatigue_event`** (new, 321 → 322): an event cycling a solved static
  study: `cycles`, `loading` fully_reversed, zero_based or ratio
  (`loading_ratio`), `scale`, and the study's `strength_reduction_factor`
  (Kf), read back.
- **`run_study`** checks a fatigue study has an event, does not mesh it, and
  names the S-N curve materials when the material has none.
- **`get_study_results`** gives a fatigue study's `life_cycles`,
  `damage_percent` and `load_factor`.

Not in this change: variable amplitude, harmonic and random vibration
events, mean-stress correction (the solve ignores it), and giving a
material an S-N curve (the API cannot).

No breaking changes.

## Capabilities

### New Capabilities
- `tools/fatigue-simulation`: constant-amplitude fatigue studies from a
  static study, solved and read back.

## Impact

- A new `adapters/solidworks/simulation_fatigue.py` mixin; `simulation.py`
  and `simulation_modes.py` gain the study type, the run check and the
  results; every adapter layer and the mock; the tool in
  `tools/simulation.py`.
- A live test on a 7075-T6 bar against its library S-N curve; docs, the
  skill's simulation reference, pitfalls and the API coverage map.
