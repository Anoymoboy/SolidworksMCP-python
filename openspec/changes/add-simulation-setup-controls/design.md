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
- Symmetry fixtures and torque, with read-back and errors as clear as the
  existing load tools.
- A study's setup can be listed and any item removed by its real name.
- A local mesh size on faces or edges.
- Displacement and von Mises at given points, and per-component maxima on
  an assembly.
- Each checked live against a hand formula.

**Non-Goals:**
- Thermal, nonlinear, dynamic studies; friction, springs, bearing
  connectors; bearing loads (see Risks); remote moments; non-uniform or
  time-dependent loads.
- Editing an item in place (remove, then add).
- Stress components other than von Mises at points; plots, iso-clipping,
  reports.

## Decisions

### D1. Fold the small additions into existing tools

Symmetry is one more `fixture_type` (it takes faces, like the others), and
torque one more `load_type` (faces and a value, like a force). Both reuse
the existing face resolution, surface checks and error paths.

### D2. Torque axis

A torque needs a reference axis as `RefGeom` (probe: a cylindrical face
fails with error 10). `axis` names one. Without it, the faces must be
cylindrical and coaxial (`FaceInspector` reports `axis_point_mm` and a
direction for cylinders; coaxial within 0.01 mm), and the adapter creates a
reference axis through the first one: `Select4` on the face, then
`InsertAxis2(True)` (probed 2026-12-03); the axis keeps SOLIDWORKS' name
(`Axis1`) and stays (the load references it). On an assembly `axis` is
required. The call is `AddForce3(2, 0, 2, ..., TorqueNFVal = T, ...,
RefGeom = axis)`, the value in N·m. A positive value turned the shaft
right-handed about the cylinder's surface axis (`axis_direction` in the
reply); `reverse` sends it negative. Spread over a whole cylinder, the
torque is distributed along it: a 200 mm shaft's end turned
T L / (2 G J) (0.0777 mm at r 10, hand 0.0776).

### D3. Bearing loads: dropped

`AddBearingLoad` refuses `Nothing` as its coordinate system (error 3), and
given a coordinate-system feature made through the API it crashed
SOLIDWORKS. With no safe route, the tool is dropped (see Risks).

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
`DeleteLoadsAndRestraints` (fixtures, loads, connectors), `DeleteContactSet`,
`DeleteMeshControl`. The delete calls return nothing, even for a name that
does not exist, so the lookup comes first and the listing read back after
decides success: the item must be gone and the count one lower. A study with results is marked stale in the reply
(`results_stale: true`); `get_study_results` already reads what SOLIDWORKS
holds, so the agent is told to run the study again.

### D6. Mesh controls

`add_mesh_control` resolves faces (as `add_fixture`) or edges (the nearest
edge to each point, as `rim_edge` does for bolts), then
`ApplyMeshControl(entities, err)`, which returns the control at the global
element size and ratio 1.4; it sets `Units` (0, mm), `ElementSize` and
`Ratio` inside `MeshControlBeginEdit` / `MeshControlEndEdit` (returns 0)
and reads them back. The size must be below the study's global element
size (`GetDefaultElementSizeAndTolerance`), else the control does nothing. An
existing mesh is not rebuilt: the reply says the next `mesh_study` or
`run_study` applies it, and `mesh_study` lists the controls it found.

### D7. Results at points

`probe_study_results` resolves each point to model coordinates (a part
point as is; an assembly point through the component's transform), then
finds the nearest node: `GetNodeDataFromEntity` on each body (a part's
bodies, or each component's) gives flat `[node, x, y, z]` in metres.
Displacements come from `GetDisplacementForEntities` (UX, UY, UZ, URES) and
von Mises from `GetStressForEntities2(True, VON, ...)` on the same body,
flat `[node, value]` pairs matched by node id. `GetDisplacementAtPoints`
returns nothing and is not used. Units: mm and MPa
(`swsStrengthUnitNewtonPerSquareMillimeter`). A point farther than 1 mm
from its nearest node is an error: it is not on the model.

### D8. Per-component stress

On an assembly, `get_study_results` asks `GetStressForEntities2` and
`GetDisplacementForEntities` once per component (the component as the
entity: the probe shows it is accepted and gives that component's nodes
only) and keeps each maximum with its node.

### D9. Code layout

- `adapters/solidworks/simulation_setup.py`: symmetry and torque helpers
  used by `simulation.py`, `list_study_setup`,
  `remove_study_item`, `add_mesh_control` (pure helpers first, then a
  `SolidWorksSimulationSetupMixin`).
- `adapters/solidworks/simulation_probe.py`: `probe_study_results` and the
  per-component reader (`SolidWorksSimulationProbeMixin`).
- `simulation.py` keeps `add_fixture` / `add_load` and gains the new
  values; its `counts` stays for `list_studies`.

### D10. The mock

The mock keeps a list of items per study with names built as SOLIDWORKS
does (`Fixed-1`, `Torque-1`, `Control-1`), so listing and
removal behave alike. Its probe returns its axial estimate at each point
(`ux = F x / (E A)`), a torque adds nothing to its reaction, and its component stress
splits the canned result per component.

## Risks / Trade-offs

- **No bearing loads.** The probe found no safe route (D3), so
  `add_bearing_load` is not in this change; the docs say to use a force on
  the half of the hole that bears (split the face first), whose total
  reaction is the same.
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

## Probe findings (2026-12-03, SOLIDWORKS 2025)

From `spikes/simulation/probe_setup_controls.py`, one case per process:
- **probe** (10 x 10 x 100 bar, 1000 N): `GetDisplacementAtPoints` returns
  `None` for points in mm or m, on or off the model, so it is not used.
  `GetNodeDataFromEntity(entity, count)` on a face (or body) returns flat
  `[node, x, y, z, ...]` with coordinates in **metres**, so no
  `GetNodeLocation` call is needed (that one raised "Parameter not
  optional"). `GetDisplacementForEntities(comp, 1, null, entities, mm)` and
  `GetStressForEntities2(True, VON, 1, null, entities, MPa)` return flat
  `[node, value, ...]`; a body works as the entity (all nodes). End-face ux
  0.004749 mm (hand 0.00476), von Mises 10.0 MPa (hand 10).
- **shaft** (d 20 x 180 with a d 30 shoulder, 100 N·m): a torque is
  `AddForce3(2, 0, 2, ..., TorqueNFVal = T, ..., RefGeom = a reference
  axis)`; with the cylinder face as `RefGeom` it fails with error 10
  (`CannotApplyForce`) under `RefDirType` 0 or 2. The value is in N·m by
  default. Read back: `ForceType` 2, `Type` 3, `Name` `Torque-1`. Von Mises
  on the mid-length cylinder by node 110.2-110.8 MPa (hand 110.3); max
  URES 0.214 mm at r 15 (hand twist 0.0140 rad).
- **half** (20 x 20 x 200 cantilever, tip 100 N; half with 50 N):
  `AddRestraint(2, ...)` works on the cut face; read back `Type` 2,
  `RestraintType` 2, `Name` `Symmetry-1`. Tip URES 0.09564 mm, whole bar
  0.09561 mm (0.03 %).
- **lug**: `AddBearingLoad(Nothing, face)` returns no load, error 3
  (`CoordinateSystemEmpty`). `IFeatureManager.InsertCoordinateSystem` with
  nothing selected makes `Coordinate System1` at the origin;
  `AddBearingLoad` with that feature (as a `VT_DISPATCH`) **crashed
  SOLIDWORKS** (RPC failure). Not retried: bearing loads are dropped (D3).
- **setup** (the axial bar with a fixture, a force, a symmetry fixture, a
  torque about a reference axis and a mesh control):
  `GetLoadsAndRestraints(i)` reads `Name`, `Type` (2 fixture, 3 load),
  `RestraintType` (fixtures) or `ForceType` (loads), `EntityCount` (a
  torque counts its face and its axis: 2) and `State` (0). The mesh
  control reads `Control-1`. `DeleteLoadsAndRestraints(name)` removed each
  in turn (count 4, 3, 2, 1, 0) and `DeleteMeshControl(name)` the control;
  both return `None`, and also `None` without error for an unknown name.
- **mesh** (100 x 40 x 5 plate, 8 mm hole, 1000 N): `ApplyMeshControl` on
  the hole face, error 0; defaults `ElementSize` 2.704 (the global size),
  `Ratio` 1.4, `Units` 0 (mm), `Layers` 1000, `State` 1. Inside
  `MeshControlBeginEdit` / `MeshControlEndEdit` (returns 0) `ElementSize`
  0.5 and `Ratio` 1.5 read back. Elements 7652 -> 15346; peak von Mises
  14.1 -> 15.9 MPa (hand Kt x net = 15.7, +1.2 %).
- **comp** (steel and 6061 bars, 10 x 10 x 50 each, bonded, 1000 N): a
  component is accepted as the entity by `GetStressForEntities2` and
  `GetDisplacementForEntities`, giving that component's nodes only (the
  same values as its body). Von Mises near 10 MPa in each; aluminium end
  URES 0.00960 mm (hand 0.00963).

- **remove** (two plates with a pin, a contact set, a fixture, a pressure,
  a remote load and gravity on an assembly study): `Type` 1 pressure, 2
  fixture, 4 gravity, 11 remote load, 34 pin (names `Pressure-1`,
  `RemoteLoads/Mass-2`, `Gravity-1`, `Pin Connector-1`). Contact sets are
  not among the loads: `ContactManager.GetContactSetAt(i)` gives
  `ContactName` (`Local Interaction-1`), `ContactSetType`, `State` and the
  source and target entity counts. `DeleteLoadsAndRestraints` removes a
  pin; `DeleteContactSet(name)` removes a contact set; both return `None`,
  also for an unknown name. The mock numbers names per label, as
  SOLIDWORKS does, and never reuses one.

- **nodes** (the steel and 6061 bars inserted with their centres at x 0
  and 50): `GetNodeDataFromEntity` on a component or its body gives the same
  nodes, in assembly coordinates (steel -25..25, aluminium 25..75);
  `Transform2.ArrayData` is the rotation then the translation in metres
  (-0.025 and 0.025 here). An assembly point is mapped with it before the
  nearest-node search; only unrotated components were checked live.

## Open Questions

All settled by the probe above (2 by dropping bearing loads). Left for
phase A: `InsertAxis2` from a selected cylindrical face for the torque's
axis (D2).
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
