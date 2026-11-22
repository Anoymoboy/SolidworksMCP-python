# Tasks

Delivered in phases, one PR each. Each phase gets a live demo with the
user, then merges, before the next phase starts.

## 1. Curves and surfaces from sketches

- [x] 1.1 Probe every phase's core calls (`spikes/surfacing/`); findings in design.md D1-D9
- [x] 1.2 Pure helpers (no COM): input checks, mm→m, deg→rad, point matching; unit tests
- [x] 1.3 Base, circuit breaker and pool for `create_curve_through_points`, `create_projected_curve`, `create_composite_curve`, `create_helix`, the six surface tools, `list_surface_bodies`; `add_spline` 3D points; wrapper tests
- [x] 1.4 Mock adapter: surface bodies with areas, curves, the spec's errors; mock tests
- [x] 1.5 Real adapter mixins (D1, D3, D8, D9), method-flagged, through `_handle_com_operation`; fake-COM unit tests
- [x] 1.6 `tools/surfacing.py`, registration, support levels, hints, catalog page, coverage rows, pitfalls
- [x] 1.7 Skill surfacing section
- [x] 1.8 Live tests `tests/live/test_live_sw_surfacing.py`; demo and merge

## 2. Knit, fill, thicken, trim, untrim, extend, offset

- [x] 2.1 `knit_surfaces`, `create_filled_surface`, `thicken_surface`, `trim_surface`, `untrim_surface`, `extend_surface`, `offset_surface` through every layer, mock included; unit tests
- [x] 2.2 Tools, docs, skill, pitfalls; live tests
- [x] 2.3 Demo and merge

## 3. Faces and fillets

- [x] 3.1 Probe the face fillet's side control and `InsertCutSurface`
- [x] 3.2 `move_face`, `delete_face`, `add_surface_fillet`, `cut_with_surface` through every layer; unit tests
- [x] 3.3 Tools, docs, skill, pitfalls; live tests
- [x] 3.4 Demo and merge

## 4. Close-out

- [x] 4.1 Benchmark-style end-to-end live test (the surfacing benchmark replay in `tests/live/test_live_sw_surfacing_benchmark_gaps.py`, from `surfacing-benchmark-gaps`); archive the change and sync specs
