# Proposal

## Why

The simulation tools solve parts and assemblies, but their documented limits
stop many ordinary stress problems before the solve:

- **Loads and fixtures.** There is no torque on a shaft, no bearing load in
  a hole and no symmetry fixture for a half model. Once added, a fixture or
  load cannot be removed: the only way to change a setup is a new study.
- **Mesh.** There is one global element size. Stress at a hole or fillet
  needs a finer mesh there, and refining the whole part is slow.
- **Results.** `get_study_results` gives one maximum for the whole model.
  Many questions ask for the stress or displacement *at a place* (mid-span,
  a hole edge), or the highest stress in one component of an assembly.

The Simulation type library (`cosworks.tlb`, read 2026-12-03) has the calls:
- `swsRestraintType_e.swsRestraintTypeSymmetric` (2) for `AddRestraint`;
- `swsForceType_e.swsForceTypeTorque` (2) for `AddForce3`, about a reference
  axis or cylindrical face (`RefGeom`);
- `ICWLoadsAndRestraintsManager.AddBearingLoad(CoordinateSystem, FirstFace,
  err)` and `ICWBearingLoad` (`XDirectionValue`, `YDirectionValue`,
  `DistributionType` sinusoidal or parabolic, `BearingLoadEndEdit` codes);
- `ICWLoadsAndRestraintsManager.DeleteLoadsAndRestraints(name)`,
  `ICWContactManager.DeleteContactSet(name)`, `ICWMesh.DeleteMeshControl(name)`;
  `ICWLoadsAndRestraints.Name`, `Type`, `EntityCount`, `State`;
- `ICWMesh.ApplyMeshControl(entities, err)` and `ICWMeshControl`
  (`ElementSize`, `Ratio`, `Layers`, `Units`, `MeshControlEndEdit`;
  `swsMeshControlError_e`);
- `ICWResults.GetDisplacementAtPoints(component, step, plane, points, units,
  err)`, `GetStressForEntities2(by_node, component, step, plane, entities,
  units, err)`, `ICWMesh.GetNodeDataFromEntity` / `GetNodeLocation`.

No GitHub issue; this is phase 6 of the simulation roadmap in this fork,
after `list_faces`, static studies, frames, frequency and buckling studies,
and assemblies.

## What Changes

- **Symmetry fixture.** `add_fixture` accepts `fixture_type: "symmetry"` on
  planar faces (a half or quarter model's cut faces).
- **Torque.** `add_load` accepts `load_type: "torque"`: `value` in N·m about
  the axis of the cylindrical faces given (or a named reference axis with
  `axis`), `reverse` flips its sense.
- **Bearing load.** A new tool, `add_bearing_load`: a force in N on a hole
  or shaft's cylindrical faces, along a reference plane's normal or a
  direction vector, distributed `sinusoidal` (default) or `parabolic`, as a
  pin or shaft would press on it.
- **Seeing and changing a setup.** Two new tools:
  - `list_study_setup` (read-only): every fixture, load, contact set,
    connector and mesh control of a study, each with its `name` as
    SOLIDWORKS holds it, its kind, its entity count and whether it is
    suppressed;
  - `remove_study_item`: deletes one of them by name. Replacing an item is
    remove then add. Results of a solved study are then stale and
    `run_study` must be called again.
  - The add tools report the real `name` SOLIDWORKS gives each item (today
    `add_fixture` and `add_load` build the name from a count).
- **Mesh control.** A new tool, `add_mesh_control`: a local element size
  (mm) and growth ratio on faces, edges or points, applied by the next
  `mesh_study` or `run_study`. `mesh_study` reports the controls it used.
- **Results at points.** A new tool, `probe_study_results`: for up to 50
  points on the model (a point in mm on a part, or `{component, point_mm}`
  on an assembly), the displacement (`ux`, `uy`, `uz`, resultant, mm) and
  von Mises stress (MPa) at the nearest mesh node, with that node's id and
  its distance from the point.
- **Stress per component.** On an assembly, `get_study_results` adds
  `component_stress`: each component's maximum von Mises stress (MPa) and
  maximum displacement (mm).
- **Guidance.** The usage skill and the simulation catalog cover the new
  tools and when to use them (half models, shafts, holes, refined stress,
  values at a place).

Not in this change: thermal or nonlinear studies; friction, springs and
bearing connectors; remote moments; non-uniform loads; editing an item in
place (remove and add instead); plots, reports and section clipping;
mesh-control layers and the blended-curvature minimum sizes.

No breaking changes: existing calls behave as today, except that the
`name` in the `add_fixture` and `add_load` replies is now SOLIDWORKS' own
(the same string in the common case).

## Capabilities

### New Capabilities
- `tools/simulation-setup-controls`: symmetry fixtures, torque and bearing
  loads, listing and removing study items, mesh controls, results at
  points and per-component stress.

### Modified Capabilities
- `agents/usage-skill`: the cross-tool requirement adds the new setup
  controls and point results to the simulation workflow.

## Impact

- **Touches COM/adapter code.** New adapter methods on the base interface
  (`add_bearing_load`, `list_study_setup`, `remove_study_item`,
  `add_mesh_control`, `probe_study_results`) and new values for
  `add_fixture` and `add_load`. They run through the circuit-breaker and
  connection-pool wrappers, the mock adapter and new mixins in
  `adapters/solidworks/simulation_setup.py` and
  `adapters/solidworks/simulation_probe.py`. All COM calls stay on the
  connect thread through `_handle_com_operation` and follow the phase 0
  marshalling rules.
- Tools: `tools/simulation.py` gains five tools (238 → 243) and the new
  values; `tool_hints.py`, `support_levels.py`, `error_classifier.py`.
- Docs: the simulation catalog page, tool counts, API coverage 2.19, the
  pitfalls catalogue, and the usage skill.
- Tests: unit tests on the mock and fake COM objects, plus live tests
  checked against hand formulas (a twisted shaft, a half model against the
  whole, a pin-loaded lug, a bar probed along its length).
