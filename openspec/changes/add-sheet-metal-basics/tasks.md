# Tasks

## 1. Live probe

- [x] 1.1 Extend `spikes/sheet_metal/spike_sheet_metal.py` to try the D5 candidates for edge flange and hem on the base-flange plate, with SolidWorks visible and a per-step timeout; verify: the spike output records one working call sequence for each (or a documented failure), findings are added to `design.md` and `docs/agents/com-api-pitfalls.md`, and proposal/spec are amended to drop any tool that cannot be built before group 3

## 2. Pure helpers

- [x] 2.1 `adapters/solidworks/sheet_metal.py` helpers (no COM): input validation, mm/deg → m/rad conversion, enum mapping for hem types, flange positions and length references, bend-allowance type names; verify with unit tests in `tests/solidworks_mcp/adapters/solidworks/test_sheet_metal.py`

## 3. Adapter interface and wrappers

- [x] 3.1 `base.py`: `create_base_flange`, `get_sheet_metal_parameters`, `set_sheet_metal_flat`, `add_edge_flange`, `add_hem` defaults returning "not implemented"; verify with base-adapter tests
- [x] 3.2 `circuit_breaker.py` and `connection_pool.py` pass-throughs; verify with their wrapper tests extended for the five methods
- [x] 3.3 `mock_adapter.py`: sheet metal state (thickness, radius, K-factor, bend count, flattened, volume) driven by the five methods, with the spec's error cases (no part, not sheet metal, second base flange, open profile without depth, point on no edge); verify with mock-adapter tests

## 4. Real adapter

- [x] 4.1 `create_base_flange` and `get_sheet_metal_parameters` in the sheet metal mixin (D1, D2, D6), method-flagged, through `_handle_com_operation`; verify with unit tests over fake COM objects (success, no feature built, `None` never passed as bend allowance)
- [x] 4.2 `set_sheet_metal_flat` via Flat-Pattern suppression (D3); verify with fake-COM unit tests for flatten, fold and the already-in-that-state case
- [x] 4.3 `add_edge_flange` with the sequence found in 1.1 (D4, D6); verify with fake-COM unit tests including a point on no edge
- [x] 4.4 `add_hem` with the sequence found in 1.1; verify with fake-COM unit tests per hem type

## 5. Tools

- [x] 5.1 `tools/sheet_metal.py` with strict input models and the five tools, registered with the other tool modules; `tool_hints.py` entries; `support_levels.py` (`add_edge_flange`, `add_hem` experimental with an `Experimental:` description opener); verify with tool tests on the mock, `tests/integration/test_support_levels.py` and the tool-description suites
- [x] 5.2 Docs: `docs/user-guide/tool-catalog/sheet-metal.md` (linked from the catalog index) and the sheet metal rows of `docs/planning/solidworks-api-coverage.md`; verify `mkdocs build --strict` passes

## 6. Skill

- [x] 6.1 `skills/solidworks-mcp/SKILL.md` sheet metal section per the usage-skill delta; verify `tests/integration/test_skill_content.py` passes

## 7. Live verification

- [x] 7.1 `tests/live/test_live_sw_sheet_metal.py`: 60 × 40 × 2 mm plate volume, parameters read back, edge flange, closed hem, flatten/fold with equal volume, error on a part without sheet metal; verify it passes on SOLIDWORKS 2025 with `SOLIDWORKS_MCP_RUN_REAL_INTEGRATION=1`
- [x] 7.2 Move edge flange and hem to `stable` once 7.1 passes and drop their `Experimental:` openers; verify the support-levels and tool-description suites pass
- [x] 7.3 Full mock suite, `ruff check src tests`, coverage gate, `mkdocs build --strict`; verify all pass

## Workflow follow-up

- Live demo sign-off with the user (`live-demo-signoff`) before merging.
- Archive the change after sign-off and sync the specs.
