# Proposal

## Why

The server can build parts but cannot answer the engineer's next question -
will it hold? - although phase 0 (`spikes/simulation/FINDINGS.md`) proved
pywin32 can run a SOLIDWORKS Simulation static study to within 0.25 % of the
hand calculation. Phase 1's `list_faces` now names the faces fixtures and
loads go on, so this change turns that proof into tools.

No GitHub issue; this is phase 2 of the simulation roadmap in this fork.

## What Changes

- A new tool family, `simulation`, for **linear static studies on the active
  part**:
  - `create_study`: a new static study (loads the Simulation add-in when it
    is not loaded) that becomes the active study;
  - `set_study_material`: a library material for the study's solid body,
    read back with its elastic modulus, Poisson's ratio and yield strength;
  - `add_fixture`: a fixed fixture on one or more faces;
  - `add_load`: a force (normal to the faces, or along a reference plane's
    normal) or a pressure (normal to the faces), on one or more faces;
  - `mesh_study`: a solid mesh at the default or a given element size, high
    or draft quality, reporting node and element counts;
  - `run_study`: solve (meshing first with defaults when there is no mesh);
  - `get_study_results`: maximum resultant displacement, displacement
    components, von Mises stress range and minimum factor of safety, each
    with the node or element where it occurs;
  - `list_studies`: every study of the part with its type, material, fixture
    and load counts, mesh state and size, and whether it has results.
- Faces are given as `face_id`s from `list_faces` or as points on the face
  (mm), so a fixture or load lands on exactly the face the agent identified.
- Units are N, MPa (N/mm2) and mm throughout, matching the rest of the
  server.
- A study argument is optional on every tool after `create_study`: omitted,
  it means the active study.
- A new error type, `simulation_unavailable`, for a missing, unloaded or
  unlicensed Simulation add-in, with a hint saying what to do.
- The usage skill gains the simulation workflow: identify faces with
  `list_faces`, set up, check with `list_studies`, run, sanity-check the
  result against a hand estimate, then report.

No breaking changes.

## Capabilities

### New Capabilities
- `tools/static-simulation`: setting up, running and reading linear static
  studies on the active part (the eight tools above and their adapter
  methods).

### Modified Capabilities
- `tools/error-boundary`: "Known SolidWorks failures are named" gains
  `simulation_unavailable`.
- `agents/usage-skill`: the skill's coverage adds the simulation workflow.

## Impact

- **Touches COM/adapter code**: eight new methods on the base adapter
  interface, the circuit-breaker and connection-pool wrappers, the mock
  adapter, and a new real-adapter mixin
  (`adapters/solidworks/simulation.py`) composed into `PyWin32Adapter`. The
  Simulation API is a separate COM library (`cosworks.tlb`) reached through
  `ISldWorks.GetAddInObject("SldWorks.Simulation")`; its objects need their
  own method-flag lists, ByRef out-parameters as `VARIANT(VT_BYREF|...)` and
  entity arrays as `VARIANT(VT_ARRAY|VT_VARIANT, ...)` (phase 0 rules). All
  calls stay on the connect thread through `_handle_com_operation`.
  `LoadAddIn` takes ~4 s the first time.
- Faces resolve through phase 1's `FaceInspector.resolve` (face ids) and
  `FaceEdgeSelector.face_at_point` (points).
- `_run_clean` moves from the selection mixin (`selection.py`) to
  `com_utils.py` so both mixins share it; selection behaviour is unchanged.
- Material library: the folder search in `documentation.py` becomes a shared
  helper and a new function reads a material's properties;
  `list_available_materials` output is unchanged.
- New tool module `tools/simulation.py`, registered in `tools/__init__.py`;
  entries in `tool_hints.py` and `support_levels.py`; a rule in
  `tools/error_classifier.py`.
- Registries a new family must join: the module list in
  `tests/integration/test_tool_descriptions.py`, `CATEGORY_LABELS` in
  `src/utils/check_tool_docs_consistency.py`, the tool counts it checks,
  the progress files, and the docs nav in `mkdocs.yml`.
- Docs: new `docs/user-guide/tool-catalog/simulation.md`, the tools
  overview, `docs/planning/solidworks-api-coverage.md` (its "Simulation /
  FEA / Flow" row and the "FEA stub" item), and the COM pitfalls catalogue.
- Skill: `SKILL.md` and a new `references/simulation.md`.
- Tests: unit tests beside each module, mock-adapter tests, and live tests
  in `tests/live/` against hand calculations.
- Needs a SOLIDWORKS licence that includes Simulation (Premium, Simulation
  Standard or higher, or the Student Edition) for real use; the mock covers
  everything else. No new Python dependencies.
