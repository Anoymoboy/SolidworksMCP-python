# Tasks

## 1. Live probes

- [x] 1.1 `spikes/sheet_metal/probe_multi_edge_flange.py`: three end flanges of the 50 × 100 × 50 channel as one feature with a 0.5 mm gap and trim side bends on; verify: one feature, one solid body, gap and trim read back, findings in `docs/agents/com-api-pitfalls.md`
- [x] 1.2 `spikes/sheet_metal/probe_miter_flange.py`: one miter flange along a channel end's outer edge chain; verify: one body, gap and trim read back, 2577.18 mm³ added, selection marks recorded in the pitfalls doc

## 2. Implementation

- [x] 2.1 Adapter: `one_feature`, `gap_mm`, `trim_side_bends` on `add_edge_flange` (real, base, circuit breaker, connection pool, mock); verify with fake-COM and pass-through unit tests
- [x] 2.2 Adapter: `add_miter_flange` (real, base, circuit breaker, connection pool, mock), with the profile plane, sketch, selection marks and clean-up on failure; verify with fake-COM unit tests for success, each failure and the clean-up
- [x] 2.3 Tool inputs and descriptions for both; `add_miter_flange` registered, hinted and stable; verify with the tool tests on the mock and the support-level suite
- [x] 2.4 Docs catalog, coverage table, skill and progress files; verify `mkdocs build --strict`, `tests/integration/test_skill_content.py` and `tests/integration/test_progress_up_to_date.py`

## 3. Live verification

- [x] 3.1 `tests/live/test_live_sw_sheet_metal.py`: the channel end as one mitred edge flange feature; verify on SOLIDWORKS 2025
- [x] 3.2 Both channel ends closed by miter flanges, 2577.18 mm³ each, one body, gap and trim read back; verify on SOLIDWORKS 2025
- [x] 3.3 sheet metal benchmark Q1 end to end through the tools only: 125.60 g; verify on SOLIDWORKS 2025

## 4. Hem position

- [x] 4.1 `HEM_POSITIONS` to SOLIDWORKS' values (inside 0, outside 1); verify with the fake-COM hem tests and the live hem test's corrected volume (623.84 mm³ for a closed 6 mm hem)
- [x] 4.2 sheet metal benchmark Q6 through the tools: 138.41 g, within the key's 138.13 ± 0.50; verify on SOLIDWORKS 2025
- [x] 4.3 Hem width / offsets ("Edit hem width"): five API routes probed, none builds; solved in `complete-sheet-metal-topics` phase 6 by a split line on the edge's end face (`add_hem` `inset_start_mm` / `inset_end_mm`, pitfall #49; sheet metal benchmark Q6 138.129 g)

## Workflow follow-up

- Live demo sign-off with the user before merging; archive and sync specs after.

## 5. Follow-ups from the benchmark

- [x] 5.1 `get_cut_list_properties` (evaluated cut-list values via by-reference `Get4`); live: sheet metal benchmark Q5's Bounding Box Area 42963.25
- [x] 5.2 Live regression tests for sheet metal benchmark Q2 (133.37 g), Q3 (195.85 mm) and Q4 (185.55 mm)
- [x] 5.3 `length_reference: tangent_bend` converted to the outer virtual sharp; live: 15 / 17 / 19 mm for outer, inner and tangent
