# Design

## Context

Phase 0 (`spikes/simulation/FINDINGS.md`, script `spike_static_bar.py`)
drove a full static study from pywin32 on SOLIDWORKS 2025 33.5.0 and
recorded the call sequence and three marshalling rules: ByRef outs as
`VARIANT(VT_BYREF | VT_I4/VT_R8)`, entity arrays as
`VARIANT(VT_ARRAY | VT_VARIANT, [...])` (a `VT_DISPATCH` array makes
Simulation throw `RPC_E_SERVERFAULT`), and null reference geometry as
`VARIANT(VT_DISPATCH, None)`. Phase 1 (add-list-faces) added
`FaceInspector.resolve` (face id -> `IFace2`) and the existing
`FaceEdgeSelector.face_at_point` resolves points. Material libraries are
already discovered by `list_available_materials`
(`adapters/solidworks/documentation.py`: user folders plus the install's
`lang\<language>\sldmaterials`) and parsed by `_parse_material_library`.

The Simulation API surface confirmed in `cosworks.tlb` (makepy of this
install) for what this change needs: `ICWStudyManager` (`StudyCount`,
`GetStudy`, `ActiveStudy`, `CreateNewStudy3`), `ICWStudy` (`Name`,
`AnalysisType`, `SolidManager`, `LoadsAndRestraintsManager`, `Mesh`,
`Results`, `CreateMesh`, `RunAnalysis`), `ICWLoadsAndRestraintsManager`
(`Count`, `GetLoadsAndRestraints`, `AddRestraint`, `AddForce3`,
`AddPressure`), `ICWMesh` (`Quality`, `MeshState`, `NodeCount`,
`ElementCount`, `GetDefaultElementSizeAndTolerance`), `ICWResults`
(`GetMinMaxDisplacement`, `GetMinMaxStress`, `GetMinMaxFactorOfSafety`).

### Live findings (task 1.1, SOLIDWORKS 2025 33.5.0 Student Edition)

Probed on a 10 x 10 x 100 mm Plain Carbon Steel bar along +X fixed at x = 0
(`spikes/simulation/probe_static_loads.py`, `probe_pressure_material.py`,
`probe_pressure_reverse.py`; detail in `com-api-pitfalls.md` #37):

- **Normal force** +1000 N moves the free end -X (pushes into the face):
  UX -0.0047488 mm vs F L / E A = 0.0047619 mm. A negative value pulls.
- **Force along a plane's normal** works with the plane's `IFeature`
  (`FeatureByName("Top Plane")`) as `RefGeom`, `RefDirType 2`, `Ucode 4`,
  `Comps [0, 0, F]`: +100 N moves the tip +Y (along the normal), 0.19068 mm
  vs F L^3 / 3 E I = 0.19048 mm.
- **Pressure** `AddPressure(0, faces, NULL, err)`: setting `Unit` to 3
  (N/mm2) does not stick (reads back 0 = Pa) inside or outside
  `PressureBeginEdit`; `Value` in **Pa** works (10e6 Pa matches 1000 N on
  100 mm2 exactly). `ReverseDirection` and `ReverseDirection2` read back true
  but do not change the result; a **negative value** pulls.
- `ActiveStudy` is an **index** (-1 with no study), set by
  `CreateNewStudy3` to the new study, and writable.
- `GetLoadsAndRestraints(i, err)`: a fixture exposes `RestraintType`, a force
  `ForceType`, a pressure `PressureType` (the others raise AttributeError).
- `MeshState` is 0 before meshing and 1 after; `Results` is `None` before a
  run. Default mesh 11 769 nodes / 7 294 elements, solve ~1.5 s.
- `GetMinMaxFactorOfSafety(True, [], NComponent, 1, err)` returns
  `[min, max]`, error 0. `NComponent` **is** the failure criterion
  (`swsFOS_NonCompositeCriterion_e`; 4 = Automatic, 0 = von Mises) - the
  audit's "no criterion argument" was wrong; the tlb names it `NComponent`.
- **Material name is not readable from Simulation**: `GetDefaultMaterial()
  .MaterialName` says "User Defined" even after `SetLibraryMaterial`, and
  `GetPropertyByName` returned values (120 GPa, 551 MPa) that do not match the
  steel the results prove was applied. `SetLibraryMaterial` does not change
  the part's own material. The part's material is readable with
  `GetMaterialPropertyName2("", <ByRef BSTR database>)`.

## Goals / Non-Goals

**Goals:**
- The SIM2-style workflow end to end: part, material, fixed faces, a normal
  force on a face, default high-quality mesh, run, maximum displacement.
- Results an agent can check: every value with its units and the node or
  element where it occurs.
- The same marshalling and threading discipline as the rest of the adapter.

**Non-Goals:**
- Other study types (frequency, buckling, thermal, nonlinear, drop test) and
  Flow Simulation - later changes; `study_type` is an enum so they can join.
- Assemblies (contacts, connectors), shells and beams.
- Fixtures other than fixed (roller, hinge, symmetry), loads other than
  force and pressure (torque, gravity, bearing, remote), non-uniform loads.
- Mesh controls, adaptive meshing, solver choice.
- Result plots and images, reports, probes and reaction forces.
- Editing or deleting existing fixtures and loads (delete the study and
  recreate it).

## Decisions

### 1. A new mixin and a session helper
`adapters/solidworks/simulation.py` holds `SolidWorksSimulationMixin`
(composed into `PyWin32Adapter` like the other mixins) and a
`SimulationSession` that, inside one COM operation, gets the add-in, the
`CosmosWorks` object, the active `CWModelDoc` and a study by name or the
active one. Pure helpers - input validation, unit conversion, the payload
builders, the run prerequisite check, the error-code names - are module
functions with no COM, unit-tested directly. *Alternative:* adding to the
features mixin. Rejected: Simulation is a separate COM library with its own
flag lists and failure modes.

### 2. Loading the add-in
`GetAddInObject("SldWorks.Simulation")`; when it returns nothing, call
`LoadAddIn(<install>\Simulation\cosworks.dll)` (install folder from
`GetExecutablePath`, as material discovery does) and ask again. Still
nothing raises `SimulationUnavailableError`, whose message the error
classifier maps to `simulation_unavailable`. Only `create_study` and the
tools that need a study may load it; `list_studies` never does (spec), so a
read never changes the user's add-in state.

### 3. Flagging Simulation objects
`sw_type_info` only knows `sldworks.tlb` interfaces, so the mixin flags
exactly the zero-argument methods it calls (`RunAnalysis`,
`GetDefaultMaterial`, `GetComponentAt`, ...) with `_FlagAsMethod`, through
the same `com_utils.flag` used by `face_selection`. Properties
(`StudyManager`, `Mesh`, `Results`, ...) are read without parentheses
(classified from the makepy wrapper in phase 0).

### 4. Faces: resolve everything first, then add
`add_fixture`/`add_load` resolve each `faces` item inside their COM
operation: a string through `FaceInspector.resolve`, a point through
`FaceEdgeSelector.face_at_point` (the 0.01 mm on-face tolerance
`select_face_edges` uses). Any failure raises before the first
`AddRestraint`/`AddForce3`, so nothing is half-added. Resolved faces are
described with `FaceInspector`'s face id, surface type and area for the
reply. *Alternative:* selecting the faces in the UI and letting Simulation
read the selection. Rejected: it disturbs the user's selection and is the
fragile path the skill warns about.

### 5. Material from the library, properties read from the same file
`set_study_material` takes `material_name` and `database`, named as
`set_material` names them. It finds the material with the existing library
discovery (its folder search refactored into a shared helper so both tools
use one search), sets the material on the part (`SetMaterialPropertyName2`,
checked by reading it back), then gives it to the study. Live (task 7.1
runs), `ICWSolidBody.SetLibraryMaterial` threw `RPC_E_SERVERFAULT` at random
on adapter-built parts and retrying never recovered, while a study created
*after* the part has its material inherits it reliably. So an empty study
(the usual create -> material order) is deleted and re-created under the same
name and made active; only a study that already has fixtures or loads calls
`SetLibraryMaterial`, and a refusal there is an error telling the agent to
create a new study. Because Simulation cannot report a study's material name
(live findings), the part's material is what `create_study` and
`list_studies` report, and what `run_study`'s material check reads; a solve
that still fails for a missing material names `set_study_material`. It reads
`EX`, `NUXY` and `SIGYLD` for the reply
from the `.sldmat` XML (UTF-16, phase 0) - Pa converted to MPa - with a new
`material_properties(path, name)` function. `_parse_material_library` and
the `list_available_materials` payload are unchanged. *Alternative:* reading
the properties back through `ICWMaterial`. Kept as a fallback only: the XML
is pure, testable and is exactly what SolidWorks applied.

### 6. Loads map onto AddForce3 / AddPressure
- Normal force: `AddForce3(1 normal, 0, -1, 0, 0, 0, [], [], False, False,
  0, 0, 0, F, [1]*6, False, False, faces, NULL, False, err)` (phase 0,
  verified). `value` is the total over all faces, which is Simulation's
  "total" option.
- Force along a plane's normal: `RefDirType = 2` (face or plane), `RefGeom`
  the plane, `Ucode = 4` (the "normal to plane" component of `Comps`),
  `Comps = [0, 0, +/-F]` for a solid (per the AddForce3 remarks).
- Pressure: `AddPressure(0 normal, faces, NULL, err)`, then
  `PressureBeginEdit`, `Value` = MPa x 1e6 (Pa, the unit it keeps), and
  `PressureEndEdit`.
- `reverse` negates the value for all three (the reverse-direction flags do
  nothing, live).
All three paths and their signs are verified live (see Live findings): a
positive normal load pushes into the face; a positive plane-direction force
acts along the plane's normal.

### 7. Mesh and run
`mesh_study` sets `Quality` (1 high, 0 draft), takes the default size and
tolerance from `GetDefaultElementSizeAndTolerance(0 mm)` or uses the given
size with tolerance 5 % of it (SolidWorks' default ratio), then
`CreateMesh(0, size, tol)`; a non-zero return is an error naming its
`swsStudyMeshError_e` value. `run_study` checks the prerequisites first (material
on every solid body, at least one fixture and one load - counted through
`GetLoadsAndRestraints`), meshes with the defaults when `MeshState` is not
`swsMeshStateExistsAndCurrent` (1), then `RunAnalysis`; a non-zero return is an error carrying
the `swsRunAnalysisError_e` name. Solve time is measured around the call.

### 8. Results
`GetMinMaxDisplacement(component, 1, NULL, 0 mm, err)` for UX, UY, UZ and
URES (components 0-3) and `GetMinMaxStress(9 von Mises, 0, 1, NULL, 3 N/mm2,
err)`, each returning `(min node, min, max node, max)`. Minimum factor of
safety through `GetMinMaxFactorOfSafety(True, [], 4, 1, err)`: all bodies,
`NComponent` = the failure criterion (4 = Automatic, SOLIDWORKS' choice for
the material - von Mises for an isotropic ductile one), shell option 1; it
returns `[min, max]` (live). The reply names the criterion as `automatic`.
`null` (not an error) when it cannot be read or the material has no yield
strength. "No results" is detected by `Results` being `None` or every call
failing, and reported as an error that says to run the study.

### 9. The study argument
Resolved by name across `GetStudy(0..StudyCount-1)`; omitted means
`ActiveStudy`. `create_study` makes its study active. A miss lists the
names that exist.

### 10. Error mapping
Expected failures raise `ToolOperationError`/`LookupError` with plain
sentences. `_run_clean` (now private to `SolidWorksSelectionMixin`,
`selection.py`) moves to `com_utils` as a shared helper both mixins call, so
the new mixin does not depend on another mixin's private method and its
unit-test harness needs no copy of it. The classifier's
existing rules (`not_found`, `no_active_document`, ...) apply; the one new
rule matches `SimulationUnavailableError`'s message to
`simulation_unavailable`.

### 11. Mock adapter
The mock keeps a dict of studies per mock part with the same fields and
validation, and returns deterministic results derived from the mock's
canned 10 mm block (an axial-bar estimate from the load value and an
assumed steel modulus) so the shapes and the flow are testable. They are
not engineering numbers and the mock says so in its docstring.

### 12. Support levels
All eight tools register as `experimental` and move to `stable` in this
change once each appears in a passing live test.

### 13. Archive order
`agents/usage-skill`'s delta here builds on the version add-list-faces
introduces; add-list-faces is archived first.

## Risks / Trade-offs

- [Load directions, pressure units, `MeshState`, `ActiveStudy` and the FOS
  call] -> resolved by the task 1.1 probe (Live findings); the FOS still
  falls back to `null` if a licence or study refuses it.
- [`set_study_material` also changes the part's material] -> the reply and
  the tool description say so; it is what SOLIDWORKS' own Apply Material
  does for a part, and the only way the material can be read back.
- [Student or lower licences may refuse some calls] -> every COM failure in
  the add-in path maps to `simulation_unavailable` with a licence hint; the
  live tests record the licence used.
- [Solve time on large parts] -> out of scope for tuning; `run_study`
  reports `solve_seconds` so slow cases are visible.
- [A wrong face gives a plausible but wrong answer] -> faces only by id or
  on-face point; replies echo each face's type and area; the skill tells the
  agent to compare with a hand estimate.
- [Developed on SOLIDWORKS 2025 Student Edition only] -> recorded in the
  live tests' evidence; no version-specific paths.
