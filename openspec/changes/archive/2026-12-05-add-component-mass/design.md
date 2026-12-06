# Design

## Context

`io._component_pairs` lists an assembly's top-level components with their
`IComponent2`; `documentation._read_material` reads a part's material.

## Probe Findings

Measured on SOLIDWORKS 2025, 2026-12-05
(`spikes/assembly/probe_component_mass.py`): a 40 x 30 x 20 mm block (no
material) and a 30 x 30 x 10 mm Plain Carbon Steel plate at x = 80 mm.

- The assembly's `CreateMassProperty2()` with `SelectedItems` set to one
  component (`VT_ARRAY | VT_DISPATCH`) and `Recalculate()` reads that
  component: the plate 0.0702 kg, 9 000 mm3, 7 800 kg/m3, centre of mass at
  (80, 0, 0) mm in the assembly; the block 0.024 kg at 1 000 kg/m3. The
  whole assembly read 0.0942 kg.
- The component's own document (`GetModelDoc2`) gives the same mass with
  the centre of mass in part coordinates.
- `IComponent2.GetBodies3(0)` raised "Parameter not optional".
- Found by the live test: a `CreateMassProperty2` made after one whose
  `SelectedItems` were set keeps that selection, even in a later tool call,
  so the whole assembly measured "unselected" read one component.

## Decisions

### D1. Measure through the assembly

One mass property per component, selected explicitly, so the centre of
mass is in assembly coordinates and the material is the component's.

### D2. The total selects every component

The assembly's mass is measured with every top-level component selected,
never with an empty selection (D1's stale selection).

### D3. Reply

Each row: `name`, `path`, `material`, `mass_kg`, `mass_g`, `volume_mm3`,
`density_kg_m3`, `center_of_mass_mm`, `share_pct`; then `count`,
`listed_mass_kg`/`_g` and `assembly_mass_kg`/`_g`.
