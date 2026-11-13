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

- [ ] 3.1 Live tests for each new tool and option; the phase 2 end-trim test corrected
- [ ] 3.2 End-to-end live test: the sample benchmark's Q1-Q5 built only through tools, every answer checked
- [ ] 3.3 Demo and merge
