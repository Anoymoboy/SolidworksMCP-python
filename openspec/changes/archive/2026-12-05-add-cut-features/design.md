# Design

## Context

`part_features.py` builds a feature through `build_feature`: it snapshots
volume and body count, runs the COM call, checks a feature appeared and the
model changed, and deletes a feature that changed nothing.
`features.py` selects sketches by name (`_select_named_feature`) and lists
the profile sketches (`_profile_feature_names`); the boss revolve, sweep and
loft use the same selection marks the cuts need.

What the probe must settle:
- `FeatureRevolve2` with `IsCut` true: whether the selected sketch's
  centreline is taken as the axis, the return value (the boss call returns
  None on SOLIDWORKS 2025), and how `ReverseDir` and both directions behave;
- `InsertCutSwept5` under late binding: the argument order, the profile and
  path marks, `CircularProfile` with no profile selected, and `Direction`;
- `InsertCutBlend` with two profiles on parallel planes.

## Probe Findings

Measured on SOLIDWORKS 2025, 2026-12-05
(`spikes/cut_features/probe_cut_features.py`), each against a hand volume:

- **Revolved cut:** the groove sketch (with its own centreline) selected
  under mark 0, `FeatureRevolve2(True, True, False, True, False, False, 0,
  0, angle_rad, 0.0, False, False, 0.0, 0.0, 0, 0.0, 0.0, True, False,
  True)` returns the feature (`Cut-Revolve1`), unlike the boss call. A
  10 x 2 mm groove in a 20 mm shaft removed 1130.973 mm^3 (hand 1130.973).
- **Swept cut:** profile under mark 1, path under mark 4 (appended),
  `InsertCutSwept5(False, False, 0, False, False, 0, 0, False, 0.0, 0.0, 0,
  0, True, True, 0.0, True, False, False, False, circular, diameter_m, 0)`
  returns `Cut-Sweep1`. A 6 mm circle along a block's edge removed a
  quarter cylinder, 424.115 mm^3 (hand 424.115). With `CircularProfile`
  true, the diameter given and only the path selected, the same cut.
- **Lofted cut:** profiles under mark 1 in order (the second appended),
  `InsertCutBlend(False, True, False, 1.0, 0, 0, False, 0.0, 0.0, 0, True,
  True)` returns `Cut-Loft1`. 20 mm and 10 mm squares 10 mm apart removed
  2333.333 mm^3 (hand 2333.333).
- `create_reference_plane` needs the full plane name (`Front Plane`).

## Goals / Non-Goals

**Goals:** the three cuts from sketches, each judged by the volume removed.
**Non-Goals:** thin cuts, other end conditions, twist, guides, tangency.

## Decisions

### D1. Where the code goes

A new `cut_features.py` mixin, built on `part_features.build_feature`, with
the sketch selection helpers from `features.py`. Tools join
`tools/part_features.py`, whose replies already carry `change` and
`measured_change`.

### D2. Inputs

- `create_cut_revolve`: `angle_deg` (0 < angle ≤ 360, default 360),
  `sketch` (default the sketch closed last), `both_directions`, `reverse`.
- `create_cut_sweep`: `path` (required), `profile` (default the sketch
  closed last that is not the path) or `circular_diameter_mm` (not both).
- `create_cut_loft`: `profiles` (two or more sketch names, in order).

### D3. The reply

The cut's `name`, its inputs as used, and `change` (volume and body count
before and after). A cut whose volume went up, or did not move, is an
error, and the feature is deleted.

### D4. The mock

The mock removes a canned volume from its part, records a feature name
(`Cut-Revolve1`, `Cut-Sweep1`, `Cut-Loft1`) and refuses unknown sketches,
a sweep with both a profile and a diameter, and a loft with fewer than two
profiles.

## Risks / Trade-offs

- A swept cut's profile must sit at the path's start; when it does not,
  SOLIDWORKS builds nothing and the error says so.

## Migration Plan

None: new tools only.
