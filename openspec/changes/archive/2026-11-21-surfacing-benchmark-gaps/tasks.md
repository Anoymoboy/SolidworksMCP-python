# Tasks

## 1. Probe

- [x] 1.1 Work the four surfacing benchmark sample questions and record each gap (proposal table); verified by the scripts under `spikes/surfacing/benchmark/`
- [x] 1.2 Probe the unverified calls: conic rho edge fillet (works), planar surface from a sketch plus edges (refused; dropped), edge points on lines (D7); verified by `spikes/surfacing/benchmark/probe_gaps*.py`
- [x] 1.3 Record the findings in `docs/agents/com-api-pitfalls.md` (pitfall #53), including the one-line 3D-sketch profile found by the live test

## 2. Build

- [x] 2.1 `create_swept_surface` guides and orientation (D1) through every layer, mock included; unit tests
- [x] 2.2 `add_surface_fillet` profiles and the separate-bodies hint (D2); unit tests
- [x] 2.3 `list_faces` surface bodies (D3); unit tests
- [x] 2.4 `list_edges` (D4), `mirror_surface` (D5), `trace_sketch_picture` (D6) through every layer; unit tests
- [x] 2.5 Tool schemas, descriptions, hints, support levels; verified by `tests/solidworks_mcp/tools/test_surfacing.py` and the tool-description check

## 3. Docs and live

- [x] 3.1 Tool catalog, skill surfacing section, API coverage, progress files
- [x] 3.2 Live tests for each new option; the benchmark replay (skipped without the benchmark files); verified by `tests/live/test_live_sw_surfacing_benchmark_gaps.py`, 6 passed on SW 2026
- [x] 3.3 Merge (approved by the user without GIF demos; the live tests and benchmark replay stand as evidence); archive this change and add-surfacing, sync specs
