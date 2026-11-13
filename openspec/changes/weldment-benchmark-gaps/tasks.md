# Tasks

## 1. Probe

- [x] 1.1 3D arcs, butt corners, profile alignment, Trim/Extend re-probe, plane cuts, Move Face, single-body mass on the sample benchmark's frame (design.md D1-D6)

## 2. Build

- [x] 2.1 Pure helpers (arc points, plane from face or point and normal, bisector normals, extension length, corner from segments); unit tests
- [x] 2.2 `add_3d_arc`, `get_sketch_lengths`; butt and alignment in `add_structural_member` / `edit_structural_member` / `get_structural_member`; `end_trim` refused
- [x] 2.3 New mixin: `trim_members_to_plane`, `miter_corner`, `get_body_mass_properties`
- [x] 2.4 Base defaults, circuit breaker, pool, mock; wrapper and mock tests
- [x] 2.5 Tools, error classifier, support levels, hints, catalog, coverage rows, pitfall #45, skill section

## 3. Verify

- [x] 3.1 Live tests for each new tool and option (butt1 centres 224.6 / 275.4, a plane trim keeping 3/4 of a post, the refusals); the phase 2 end-trim test corrected; all passing on SW 2025
- [x] 3.2 End-to-end live test passing on SW 2025: Q1 18101.41 g, Q2 13924.58 mm, Q3 77001.15 g, Q4 94379.41 g, Q5 4602.03 g (8.5 min, timeout raised to 20 min)
- [x] 3.3 Demo and merge (the benchmark demo approved 2026-11-13)
