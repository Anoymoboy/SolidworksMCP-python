# Design

## Probe Findings

Measured on SOLIDWORKS 2025 (Student Edition, Flow Simulation 2025),
2026-12-06 (`spikes/simulation/probe_flow.py`): a closed pipe revolved
about y, bore 10 mm, y = 0 to 200 mm, 5 mm end caps, saved first.

- `swApp.GetAddInObject("FloWorks.App")` returns an object that answers to
  no names and refuses `IAppApi`; `floworks.tlb` is not usable from
  Python. The documented API is: `Dispatch("NIKCommonApi2.BaseApiObject")`,
  `LoadProductAPI2("Flow Simulation", "2025")` (True),
  `Attach2RunningObject()` → `ActiveDocument()` (the active part).
  Methods must be called, properties read (`Name`, `Value`, `Type`).
- `ModelDoc.CreateProjectFromTemplate(path, name)` with
  `C:\ProgramData\COSMOS Applications\Flow Simulation 2025\template\internal_water.fwp`
  (the only template installed) made project `Pipe`; `GetProjectNames()`
  read `('Pipe',)`.
- `FDAProject.CreateTemporaryFeature(2)` gives a boundary condition; its
  `IParametrizedFeature.EnumParameters()` lists parameters by `Type`:
  41 condition type (`SetLongValue`), 19 velocity, 18 volume flow, 17 mass
  flow, 9 environment pressure, 24 static pressure, 25 total pressure (SI,
  `SetValue`, 0 = ok). Velocity 0.01 m/s read back 0.01; the environment
  pressure defaults to 101 325 Pa.
- Faces: selected in SOLIDWORKS (`IEntity.Select4`), then
  `ITopologyBasedFeature.UpdateReferenciesFromSelection(0)` returned 1 and
  `GetReferencesNames()` read `('Revolve1//Face<5>',)`; with 1
  (`nikFTR_face`) it returned 0. `AddTemporaryFeature(feature)` True; names
  `Inlet Velocity 1`, `Environment Pressure 2`.
- Goals: `CreateTemporaryFeature(12)`, `GetInterface("IParameterGoal")`,
  `SetParameter(3)` (static pressure) returned 0; `SetValueToCalculate(2)`
  (average) returned 0, and returned 4 on a volume flow goal (it has no
  average: it is a total). Names `SG Average Static Pressure 1`,
  `SG Volume Flow Rate 3`.
- `Solve2(True, True, True, False)` returned False at once, the solver
  never started. In the UI, Run asked "reset the computational domain?"
  then "reset mesh settings?": the template's domain did not fit the part.
  `ModelDoc.Rebuild(True, True, False, True, False)` first (reset domain and
  mesh) made `Solve2` return True after 6 s, no dialog.
- `CreateResultHandler()`, `LoadLastResults()`,
  `GetGoalsCalculationResults2().GetGoalsEnum()`, `Next()` until None:
  `GetGoalName()`, `GetLastCalculatedValue()` (SI). Inlet average static
  pressure 101 325.697 Pa, outlet 101 325.000 Pa: 0.697 Pa drop; hand,
  32 mu L V / D^2 = 0.64 Pa plus the entrance 1.25 x rho V^2 / 2 = 0.06 Pa,
  0.70 Pa. Outlet volume flow -7.779e-7 m^3/s (out is negative); hand
  V pi D^2 / 4 = 7.854e-7. The service goals (`dm/m`, `Serv Press`, ...)
  follow the user's goals.

## Decisions

### D1. The documented API, attached per call

Each tool loads the product API, attaches to the running SOLIDWORKS and
takes the active document, on the connect thread inside
`_handle_com_operation`, and checks it is the part the server has open.
The year comes from `swApp.RevisionNumber()` (major + 1992).

### D2. A saved part, an internal project

Flow Simulation keeps its project beside the part, so
`create_flow_project` refuses an unsaved part. The default template is
`internal_water`; `template` may name another `.fwp`. A project name
already on the part is refused.

### D3. Boundaries and goals by kind

`add_flow_boundary` maps `condition` to the type code and the value
parameter; `add_flow_goal` maps `parameter` and `calculate`. Volume and
mass flow goals take no `calculate`. Faces are selected, then taken from
the selection; each reply reads back the feature name, the references and
(boundaries) the value.

### D4. Run: rebuild, then solve

`run_flow_project` refuses a project with no pressure opening (an internal
flow needs one) or no goal, saves the part, rebuilds with domain and mesh
reset, solves, and returns the goals. A False from `Solve2` is an error
naming `GetLastRebuildError()` when it has text.

### D5. Results

User goals only (service goals left out), each with `name`, `value` and
`unit` (Pa, m/s, m^3/s, kg/s, K) taken from the goal's parameter, which
the name carries.
