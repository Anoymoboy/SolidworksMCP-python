# Tasks

## 1. Live probe of the unverified Simulation calls

- [x] 1.1 Probe script in `spikes/simulation/` on the phase 0 bar and a 10 x 10 x 100 mm cantilever (built by script): sign of the axial displacement under a normal force with and without a negative value; a force along Top Plane's normal (`RefDirType 2`, `Ucode 4`, `Comps [0, 0, F]`) and its sign; a pressure equal to F/A set through `AddPressure` + `Unit`/`Value` matching the force result; `MeshState` before and after meshing; `ActiveStudy` (index or object) and setting it; `GetLoadsAndRestraints` objects and how to tell a fixture from a load; `GetMinMaxFactorOfSafety(BAllBodies, ArraySelectedEntities, NComponent, NShellOptions, ErrorCode)` - the arguments that mean "all bodies" and the return layout (there is no criterion argument; record which criterion SolidWorks applies); `CWSolidBody.GetDefaultMaterial` name. Verify: findings recorded in `design.md` and `com-api-pitfalls.md`; any decision that changes switched and the spec amended before group 2

## 2. Pure helpers (no COM)

- [x] 2.1 `adapters/solidworks/simulation.py` pure helpers: input validation (study name, `study_type`, `fixture_type`, `load_type`/`direction`/`value` rules, `quality`, `element_size_mm`, `faces` items), unit conversion (Pa <-> MPa, m <-> mm), results payload builder from `(min node, min, max node, max)` tuples, run-prerequisite check, `swsRunAnalysisError_e`/`swsStudyMeshError_e` name tables; verify with unit tests in `tests/solidworks_mcp/adapters/solidworks/test_simulation*.py`
- [x] 2.2 Material library: refactor the folder search out of `list_available_materials` into a shared helper, and add a separate `material_properties(path, name)` that reads `EX`, `NUXY`, `SIGYLD` (leaving `_parse_material_library` and the `list_available_materials` payload unchanged); verify the existing `list_available_materials` tests pass unchanged and new tests read the three properties from a fixture library (UTF-16)

## 3. Adapter interface and wrappers

- [x] 3.1 `base.py`: the eight methods with documented payloads, each defaulting to ERROR "not implemented"; verify with a base-adapter test per method
- [x] 3.2 `circuit_breaker.py` and `connection_pool.py`: pass-throughs for the eight methods; verify with wrapper tests
- [x] 3.3 `mock_adapter.py`: per-part studies, the same validation and errors, deterministic results from the canned block; verify with mock-adapter tests covering the full workflow and each error

## 4. Real adapter

- [x] 4.1 Move `_run_clean` from `SolidWorksSelectionMixin` to a shared `com_utils` helper used by both mixins (existing selection tests unchanged); `SimulationSession` (add-in load, `CosmosWorks`, active doc, study lookup) and `SimulationUnavailableError`; `create_study` and `list_studies` in `SolidWorksSimulationMixin`, composed into `PyWin32Adapter`; verify with unit tests over fake COM objects (add-in already loaded, loaded on demand, unavailable; duplicate name; listing without loading the add-in)
- [x] 4.2 `set_study_material`, `add_fixture`, `add_load` (face resolution before any add; normal force, plane-direction force, pressure; `reverse`); verify with fake-COM unit tests including a bad face adding nothing and the exact `AddForce3`/`AddPressure`/`AddRestraint` arguments
- [x] 4.3 `mesh_study`, `run_study` (prerequisites, default mesh, error-code names, solve time), `get_study_results` (components, von Mises, FOS `null` fallback, no-results error); verify with fake-COM unit tests
- [x] 4.4 `error_classifier.py`: `simulation_unavailable` rule and hint; verify with classifier tests

## 5. Tools

- [x] 5.1 `tools/simulation.py` with the eight tools and their input models, registered in `tools/__init__.py`; hints in `tool_hints.py` (`list_studies` and `get_study_results` read-only); all `experimental` in `support_levels.py`; the module added to `tests/integration/test_tool_descriptions.py`; verify with tool tests on the mock and the description/hints/support-level suites
- [x] 5.2 Docs: `docs/user-guide/tool-catalog/simulation.md`, nav in `mkdocs.yml`, the tools overview card, `CATEGORY_LABELS` in `src/utils/check_tool_docs_consistency.py`, tool counts (`--fix`), `docs/planning/solidworks-api-coverage.md` simulation rows, regenerated progress files; verify `check_tool_docs_consistency.py --category` reports no drift for this change and `mkdocs build --strict` passes

## 6. Skill

- [x] 6.1 `SKILL.md` simulation section and `references/simulation.md` (workflow, units, face choice with `list_faces`, prerequisites, reading results, a hand-estimate check, known limits); verify `tests/integration/test_skill_content.py` passes

## 7. Live verification

- [x] 7.1 `tests/live/test_live_sw_static_simulation.py`: axial bar (max resultant within 2 % of F L / E A, axial direction correct), cantilever with a Top-Plane-normal force (tip deflection within 5 % of F L^3 / 3 E I), pressure equivalent to the bar force, the error paths (no fixture, unknown study, bad face) and `list_studies` after each step. Verify: passes on SOLIDWORKS 2025 with `SOLIDWORKS_MCP_RUN_REAL_INTEGRATION=1`
- [x] 7.2 Move the eight tools to `stable` once 7.1 passes; verify the support-levels and description suites
- [x] 7.3 Full mock suite, `ruff check src tests`, coverage gate, `mkdocs build --strict`; verify all pass

## Workflow follow-up

- Live demo sign-off with the user (`live-demo-signoff`), including SIM2 checked against the user's own answer (the benchmark files stay on the user's machine, outside the repo).
- Archive add-list-faces first, then this change, and sync the specs.
