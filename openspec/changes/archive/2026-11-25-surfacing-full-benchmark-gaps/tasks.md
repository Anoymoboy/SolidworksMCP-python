# Tasks

## 1. Probe

- [x] 1.1 Find an API route for boundary-surface end conditions (D1): all three probes recorded as failing (design.md D1); the user chose to refuse end conditions clearly
- [x] 1.2 Check the filled-surface options (D5): on a clean Q13 hole loop every option gave 8,396.46 mm², and changing them by definition loses the body; the tool refuses them like the boundary end conditions. Verified by `spikes/surfacing/benchmark/probe_fill_clean.py` and `probe_fill_def.py`
- [x] 1.3 Record the findings (ruled-surface marks and angle, delete hole, box base centre, boundary crash on a segment selection, D1 outcome) in `docs/agents/com-api-pitfalls.md` pitfall #53

## 2. Build

- [x] 2.1 `get_sketch_geometry`, `add_ellipse` angle, `add_arc` direction (D6) through every layer, mock included; unit tests; `get_sketch_geometry` checked live on Part-H1001 Sketch1 (16 segments, 2 construction)
- [x] 2.2 `list_model_dimensions` lists each dimension once (D7): the benchmark's empty result did not reproduce on a fresh server (37 found on Part-H1001), but Revolve1 repeated Sketch1's 14; unit test `test_list_model_dimensions_lists_a_sketch_dimension_once`
- [x] 2.3 `create_ruled_surface` (D2) and `delete_hole` (D3) through every layer; unit tests; checked live: Q9 trims to 102,333.77 mm², Q3 pad 333.78 mm²
- [x] 2.4 `measure_cavity_volume` (D4) through every layer; unit tests; checked live on Part-H1001 at B = 55 (515,522.69 mm³ below MAX)
- [x] 2.5 `create_boundary_surface` edge curves and refused end conditions (D1), `create_filled_surface` refuses curvature control and optimize (D5), `create_sweep` profile, guides and orientation; unit tests
- [x] 2.6 Tool schemas, descriptions, hints, support levels; verified by the tool tests and the tool-description check

## 3. Docs and live

- [x] 3.1 Tool catalogs, the skill's surfacing section, API coverage, progress files
- [x] 3.2 Live tests for each new tool and option
- [x] 3.3 Full-benchmark replay with MCP tools only (skipped without the benchmark parts), checking Q2-Q14 against the known answers and reporting Q15-Q17 and the likely-wrong questions; verified by `tests/live/test_live_sw_surfacing_full_benchmark.py`
- [x] 3.4 Fast suite, coverage, strict docs; PR to the fork, CI green, merge; archive and sync specs
