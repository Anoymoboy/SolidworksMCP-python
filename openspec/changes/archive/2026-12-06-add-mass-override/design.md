# Design

## Probe Findings

Measured on SOLIDWORKS 2025, 2026-12-06
(`spikes/mass/probe_mass_override.py`): a 40 x 30 x 20 mm block, 24 g with
no material, centre (20, 15, 10) mm.

- `GetOverrideOptions()` then `OverrideMass = True`,
  `SetOverrideMassValue(1.234)`, `OverrideCenterOfMass = True`,
  `SetOverrideCenterOfMassValue(VT_ARRAY | VT_R8 [0.01, 0.02, 0.03], "")`
  and `SetOverrideOptions(options, 1, None)`: every later
  `CreateMassProperty2` read 1.234 kg at (10, 20, 30) mm, volume unchanged.
- A plain list for the centre is "Parameter not optional".
- `OverrideMass = False` alone does not clear (reads back True); with the
  value set to 0 first it does. The computed centre comes back only after
  `ForceRebuild3`.

## Decisions

### D1. The active configuration only

`SetOverrideOptions(..., 1, None)` (this configuration), as the dialog
does by default.

### D2. Read back, or fail

Each call reads a fresh mass property after setting: a mass or centre that
does not match (or a flag still set after `clear`) is an error.

### D3. Reply

`cleared`, `configuration`, `before` and `after`, each with `mass_kg`,
`center_of_mass_mm`, `volume_mm3`, `mass_overridden` and
`center_of_mass_overridden`.
