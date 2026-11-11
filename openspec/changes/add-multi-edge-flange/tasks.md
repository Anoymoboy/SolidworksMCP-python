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

## Workflow follow-up

- Live demo sign-off with the user before merging; archive and sync specs after.
- Open: `add_edge_flange`'s `length_reference` changes nothing and `tangent_bend` builds nothing (separate fix).
