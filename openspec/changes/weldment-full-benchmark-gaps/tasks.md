# Tasks

## 1. Probe

- [x] 1.1 Reproduce each gap on the benchmark files (Q9 corner, Q11 diagonal, Q17 edit failure, Q21 and Q22 cut list, Q22 view) and confirm the D4 root cause; verified by the probe script's output under `spikes/weldments/` (Q22 did not reproduce; see D4)
- [x] 1.2 Probe `LocateProfilePoint` on the D3 legs: value when unset, accepted object, effect (D5); verified by a leg's centre of mass moving 36 mm
- [x] 1.3 Probe the `edit_structural_member` write paths on the Q17 feature: `Groups`, `ISetGroups`, in-place edit (D6); verified by a 180° edit succeeding
- [x] 1.4 Record the findings in `docs/agents/com-api-pitfalls.md`, the skill's weldment section (`skills/solidworks-mcp/SKILL.md`) and `references/errors-and-limits.md`

## 2. Build

- [x] 2.1 Pure helpers (offset bisector planes, farthest end vertex along an axis, extension length to a plane, pierce point from a bounding box); verified by unit tests beside each helper's module
- [x] 2.2 Cut list: one shared folder walker; `manage_cut_list` creates folders with `automatic: true`; `get_cut_list_properties` uses the walker (D4); verified by `test_weldment_cut_lists*.py` and `test_documentation*.py`
- [x] 2.3 Mock: `manage_cut_list` in `mock_weldments.py` and `get_cut_list_properties` in `mock_adapter.py` handle a weldment with no folders; verified by `test_mock_weldments.py`
- [x] 2.4 `miter_corner`: `gap_mm` and squaring off angled ends (D1, D2); verified by `test_weldment_corners*.py`
- [x] 2.5 Mock: `miter_corner` takes `gap_mm` and reports it; verified by `test_mock_weldments.py`
- [x] 2.6 `trim_members_to_plane`: `extend` and `gap_mm`; the `end_trim` refusal points to it (D3); verified by `test_weldment_corners*.py` and `test_weldments*.py`
- [x] 2.7 Mock: `trim_members_to_plane` takes `extend` and `gap_mm`; verified by `test_mock_weldments.py`
- [x] 2.8 `pierce_point` on `add_structural_member` / `edit_structural_member`, read back by `get_structural_member` (D5); verified by `test_weldments_members*.py`
- [x] 2.9 Mock: `pierce_point` stored per member feature and read back; verified by `test_mock_weldments.py`
- [x] 2.10 `edit_structural_member` write fallback (D6); verified by `test_weldments_members*.py`
- [x] 2.11 View orientation from `view_type` (D7) in `io.py`, with the `orientation` default removed from `tools/drawing.py`; verified by the io and drawing tool tests
- [x] 2.12 Mock: `create_drawing_view` in `mock_adapter.py` reports the orientation chosen by the same rule; verified by `test_mock_adapter*.py`
- [x] 2.13 Base signatures, tool schemas and descriptions, error classifier rules; verified by `tests/solidworks_mcp/tools/test_weldments*.py` and the tool-description check

## 3. Docs

- [x] 3.1 Tool reference pages for the changed tools; verified by `dev-docs-strict`
- [x] 3.2 Skill: the weldment and benchmark guidance uses the new options and drops the workarounds

## 4. Verify

- [x] 4.1 Live tests (`tests/live/test_live_sw_weldment_benchmark_gaps.py`, on copies of the benchmark files): Q9 leg 240,457.50 mm³ (649.24 g); Q11 diagonal 672 mm² × 463√2 mm (the total 16209.73 g follows); Q17 legs' centres of mass with `pierce_point` and the 180° edit; Q21 Cut-List-Item3 holds 4 bodies with `automatic`; Q22 isometric view and 533.4 in the table
- [x] 4.2 Lint, unit tests (`not solidworks_only`), docs strict build
- [ ] 4.3 Demo, PR to the fork, CI green, merge
