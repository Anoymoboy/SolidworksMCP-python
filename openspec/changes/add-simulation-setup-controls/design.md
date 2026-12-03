# Design

## Context

The simulation tools live in `adapters/solidworks/simulation*.py` (a
`SimulationSession` per call, late-bound `cosworks` objects flagged as
methods, entities passed as `VARIANT(VT_ARRAY|VT_VARIANT, ...)`, outputs
through `_out_int()`), with tools in `tools/simulation.py`. Faces resolve
through `SimulationSession.resolve_faces` (a `face_id`, a point on a part,
or `{component, point_mm}` on an assembly). Every add tool counts fixtures
and loads with `SimulationSession.counts` and builds the reply's `name`
from the count (`Fixed-2`), without reading it back.

The type library (`cosworks.tlb`, read 2026-12-03 with
`pythoncom.LoadTypeLib`) gives the calls listed in the proposal. What it
does not say, and the probe must settle:
- what `RefGeom` a torque accepts (a cylindrical face, a reference axis, or
  both), and how `Ucode` / `Comps` / `TorqueNFVal` carry it in `AddForce3`;
- what `AddBearingLoad`'s `CoordinateSystem` must be (a coordinate-system
  feature is the documented input; whether `Nothing` or a reference plane
  works), and how `Direction`, `XDirectionValue` / `YDirectionValue` map to
  a force in that system;
- `GetDisplacementAtPoints`' point array (metres or mm, flat or nested) and
  return shape, and whether `GetStressForEntities2` by node on a face gives
  node ids with values;
- the `ICWMeshControl` units and whether `ApplyMeshControl` needs a
  `MeshControlBeginEdit` / `EndEdit` pair to take a size;
- whether `DeleteLoadsAndRestraints` also deletes connectors, and the
  `ICWLoadsAndRestraints.Type` codes of torque, bearing load and symmetry.

## Goals / Non-Goals

**Goals:**
- Symmetry fixtures, torque and bearing loads, with read-back and errors as
  clear as the existing load tools.
- A study's setup can be listed and any item removed by its real name.
- A local mesh size on faces or edges.
- Displacement and von Mises at given points, and per-component maxima on
  an assembly.
- Each checked live against a hand formula.

**Non-Goals:**
- Thermal, nonlinear, dynamic studies; friction, springs, bearing
  connectors; remote moments; non-uniform or time-dependent loads.
- Editing an item in place (remove, then add).
- Stress components other than von Mises at points; plots, iso-clipping,
  reports.

## Decisions

### D1. Fold the small additions into existing tools

Symmetry is one more `fixture_type` (it takes faces, like the others), and
torque one more `load_type` (faces and a value, like a force). Both reuse
the existing face resolution, surface checks and error paths. A bearing
load has its own inputs (a direction across the axis, a distribution), so
it is its own tool, `add_bearing_load`.

### D2. Torque axis

A torque needs an axis. Default: the common axis of the given cylindrical
faces (`FaceInspector` already reports `axis_point_mm` and an axis
direction for cylinders; two faces are coaxial when their axes coincide
within 1e-5 m). Passed as `RefGeom` the first cylinder itself, if the probe
shows `AddForce3` takes it; otherwise the tool needs `axis`, the name of a
reference axis, and the reply says so. `axis` always overrides.

### D3. Bearing load coordinate system

`AddBearingLoad` wants a coordinate system whose Z is the hole's axis. If
the probe finds no route without one, the adapter creates a temporary
coordinate-system feature on the hole (origin on the axis, Z along it, X
along the requested direction projected across the axis), names it
`MCP Bearing CS-n`, and keeps it (the load references it). The reply names
it. The X value is then the force and Y zero, so the direction is always
the coordinate system's X.

### D4. Real names, and the setup listing

The add tools read `Name` from the object SOLIDWORKS returns instead of
building it from a count. `list_study_setup` walks
`LoadsAndRestraintsManager` (`Count`, `GetLoadsAndRestraints(i)`), the
contact manager's sets and the mesh's controls (`GetMeshControlAt`), maps
each `Type` code to a `kind` and `type` (the codes found by the probe, in a
table beside `CONNECTOR_TYPES`), and reads `EntityCount` and `State`
(suppressed). Bolts and pins stay `connector`s (types 36 and 34).

### D5. Removing

`remove_study_item` looks the name up in the listing (exact match first,
then case-insensitive), then deletes it with the call for its kind:
`DeleteLoadsAndRestraints` (fixtures, loads, connectors, unless the probe
shows connectors need another call), `DeleteContactSet`,
`DeleteMeshControl`. It reads the listing back and fails if the item is
still there. A study with results is marked stale in the reply
(`results_stale: true`); `get_study_results` already reads what SOLIDWORKS
holds, so the agent is told to run the study again.

### D6. Mesh controls

`add_mesh_control` resolves faces (as `add_fixture`) or edges (the nearest
edge to each point, as `rim_edge` does for bolts), then
`ApplyMeshControl(entities, err)`; it sets `Units` (mm), `ElementSize` and
`Ratio` inside `MeshControlBeginEdit` / `EndEdit` and reads them back. The
size must be below the study's default element size
(`GetDefaultElementSizeAndTolerance`), else the control does nothing. An
existing mesh is not rebuilt: the reply says the next `mesh_study` or
`run_study` applies it, and `mesh_study` lists the controls it found.

### D7. Results at points

`probe_study_results` resolves each point to model coordinates (a part
point as is; an assembly point through the component's transform), then
finds the nearest node: `GetNodeDataFromEntity` on the face or body at
the point gives candidate node ids, `GetNodeLocation` their coordinates.
Displacements come from `GetDisplacementForEntities` (or
`GetDisplacementAtPoints`, whichever the probe shows returns per-node
values) and von Mises from `GetStressForEntities2(True, VON, ...)` on the
same entity, matched by node id. Units: mm and MPa
(`swsStrengthUnitNewtonPerSquareMillimeter`). A point farther than 1 mm
from its nearest node is an error: it is not on the model.

### D8. Per-component stress

On an assembly, `get_study_results` asks `GetStressForEntities2` and
`GetDisplacementForEntities` once per component (the component as the
entity, if accepted; else its bodies) and keeps each maximum.

### D9. Code layout

- `adapters/solidworks/simulation_setup.py`: symmetry and torque helpers
  used by `simulation.py`, `add_bearing_load`, `list_study_setup`,
  `remove_study_item`, `add_mesh_control` (pure helpers first, then a
  `SolidWorksSimulationSetupMixin`).
- `adapters/solidworks/simulation_probe.py`: `probe_study_results` and the
  per-component reader (`SolidWorksSimulationProbeMixin`).
- `simulation.py` keeps `add_fixture` / `add_load` and gains the new
  values; its `counts` stays for `list_studies`.

### D10. The mock

The mock keeps a list of items per study with names built as SOLIDWORKS
does (`Fixed-1`, `Torque-1`, `Bearing Load-1`, `Control-1`), so listing and
removal behave alike. Its probe returns its axial estimate at each point
(`ux = F x / (E A)`), its torque and bearing loads add to the reaction as a
force (a bearing load) or nothing (a torque), and its component stress
splits the canned result per component.

## Risks / Trade-offs

- **No coordinate-system route for bearing loads.** If the adapter cannot
  create a coordinate system through the API either, `add_bearing_load` is
  dropped from this change and the docs say to use a force on the half of
  the hole that bears (the tool count then drops by one).
- **Nearest node is not the point.** A node can be up to half an element
  away; the reply gives `distance_mm`, and the docs say to add a mesh
  control where a value at a place matters.
- **Singularities.** Probing at a fixed edge or a sharp corner reports a
  mesh-dependent value; the skill tells agents to probe away from
  fixtures and re-entrant corners.
- **Stale results after removal.** SOLIDWORKS keeps the last results until
  the next solve; the reply flags them stale rather than deleting them.
- **Solver dialogs.** New load types may raise dialogs the probe did not
  meet; any found are refused up front, as for bolts.

## Migration Plan

Additive. Existing calls behave as before; only the reply `name` of
`add_fixture` and `add_load` becomes SOLIDWORKS' own. Rollback is reverting
the change.

## Open Questions

To be settled by the probe (task 1.1), each case in its own process:
1. Torque `RefGeom` (cylinder face or reference axis) and `AddForce3`
   argument layout; sign convention.
2. `AddBearingLoad`'s coordinate system and the direction mapping; the
   `BearingLoadEndEdit` codes met.
3. `GetDisplacementAtPoints`, `GetDisplacementForEntities` and
   `GetStressForEntities2` return shapes and units; whether a component is
   accepted as an entity.
4. `ApplyMeshControl` and the `ICWMeshControl` edit pair; units.
5. `ICWLoadsAndRestraints.Type` codes for symmetry, torque and bearing
   loads; whether `DeleteLoadsAndRestraints` removes connectors.
