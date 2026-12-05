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

## Goals / Non-Goals

**Goals:** the three cuts from sketches, each judged by the volume removed.
**Non-Goals:** thin cuts, other end conditions, twist, guides, tangency.

## Decisions

### D1. Where the code goes

A new `cut_features.py` mixin, built on `part_features.build_feature`, with
the sketch selection helpers from `features.py`. Tools join
`tools/modeling.py` beside `create_cut_extrude`.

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
