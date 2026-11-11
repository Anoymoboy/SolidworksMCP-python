# Tasks

## 1. Live probe

- [x] 1.1 `spikes/sheet_metal/probe_multi_edge_flange.py`: three end flanges of the 50 × 100 × 50 channel as one feature with a 0.5 mm gap and trim side bends on; verify: one feature, one solid body, gap and trim read back, findings in `docs/agents/com-api-pitfalls.md`

## 2. Implementation

- [x] 2.1 Adapter: `one_feature`, `gap_mm`, `trim_side_bends` on `add_edge_flange` (real, base, circuit breaker, connection pool, mock); verify with fake-COM and pass-through unit tests
- [x] 2.2 Tool input fields and description; verify with the tool tests on the mock
- [x] 2.3 Docs catalog and skill; verify `mkdocs build --strict` and `tests/integration/test_skill_content.py`

## 3. Live verification

- [x] 3.1 `tests/live/test_live_sw_sheet_metal.py`: the closed channel end as one feature, one body, mitred volume below the three-feature volume; verify on SOLIDWORKS 2025
- [x] 3.2 Solve sheet metal benchmark Q1 end to end through the tools and record the mass (126.66 g; volume 46911.77 mm³)

## Workflow follow-up

- Live demo sign-off with the user before merging; archive and sync specs after.
