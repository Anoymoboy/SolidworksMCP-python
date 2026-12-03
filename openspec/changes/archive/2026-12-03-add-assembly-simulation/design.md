# Design

## Context

The simulation tools (phases 2-4) run static, frequency and buckling
studies on a part. Every adapter method starts with `_part_problem`, which
refuses any document that is not a part. Faces are resolved by
`SimulationSession.resolve_faces` from `list_faces` ids or points on the
part.

Assemblies already have face handling elsewhere: `add_mate` names a face by
the component instance name and a point in that part's coordinates, and
`FaceEdgeSelector.component_faces(component)` returns the component's faces
in the assembly's context (measured on SOLIDWORKS 2026: geometry in the
part's own coordinates; `IEntity::GetComponent` returns the component).

The Simulation type library (`cosworks.tlb`, read 2026-12-02):

| Need | Member |
| --- | --- |
| Global contact | `ICWStudy.ContactManager`: `SetGlobalContact(type, option)`, `GetGlobalContact(type, option)`; `swsContactType_e`: 0 bonded, 1 free (allow penetration), 2 no penetration |
| Contact sets | `CreateContactSet(type, source[], target[], err)` / `CreateContactSet2(type, selectionType, ...)`; `ICWContactSet` (`ContactSetType`, source and target entity counts, `ContactSetBeginEdit` / `EndEdit`); `ContactSetCount`, `GetContactSetAt` |
| Touching faces | `FindTouchingFacePairs(componentBodies, faces)` |
| Bolts | `ICWLoadsAndRestraintsManager.AddBoltConnector(boltType, head[], nut[], err)`; `swsBoltType_e` 0 standard with nut; `ICWBoltConnector`: `BoltShankDiameterValue`, `HeadDiameterValue`, `PreLoadForceValue`, `SetLibraryMaterial`, `BoltConnectorBeginEdit` / `EndEdit` (`swsBoltConnectorEndEditError_e`); add errors in `swsBoltConnectorError_e` |
| Pins | `AddPinConnector(comp1[], comp2[], err)` (`swsPinConnectorError_e`: faces must be concentric cylinders on different bodies); `ICWPinConnector.IncludeTypeWithKey`, `PinConnectorBeginEdit` / `EndEdit` |
| Connector forces | `ICWResults.GetConnectorForces2(step, name, units, err)` |
| Materials | `ICWSolidManager.SetLibraryMaterialToAllBodiesByCompName(comp, lib, name)`; `ICWSolidComponent.ComponentName` |

The return shapes of `GetConnectorForces2` and `GetGlobalContact`, which
contact-set type values a linear static study takes (the library only
names nonlinear and thermal sets), and whether assembly-context faces are
accepted by the Simulation calls are not documented; the probe (task 1.1)
settles them.

## Goals / Non-Goals

**Goals:**
- Static, frequency and buckling studies on assemblies through the existing
  tools, with faces named as `add_mate` names them.
- Per-component materials, global and pairwise contact (bonded, no
  penetration, free), bolt and pin connectors, and their forces, each
  checked against a hand calculation or equilibrium.

**Non-Goals:**
- Shrink fits, virtual walls, friction, springs, bearings, rigid, link,
  elastic and weld connectors.
- Contact pressure or per-component stress results.
- Nonlinear studies, and editing or deleting contacts and connectors.
- Beams in assembly studies (`set_study_beams` stays part-only).

## Decisions

### D1. One gate for part or assembly

`_part_problem` gains a sibling, `_study_doc_problem(adapter, operation,
assembly_ok=True)`, that accepts a part or an assembly. The simulation
methods use it; `set_study_beams` and `create_solid_copy` keep the part-only
gate. The three new tools refuse a part ("contacts and connectors join
components of an assembly").

### D2. Faces on an assembly: component and point

On an assembly, a `faces` item is `{"component": name, "point_mm": [x, y,
z]}`. `SimulationSession.resolve_faces` finds the component by its instance
name (`GetComponentByName`, as `add_mate` does), then
`FaceEdgeSelector.face_at_point(component_faces(component), point)`. The
summary carries `component` in place of `face_id`. This reuses a measured
convention, avoids a second id scheme, and cannot confuse coincident faces
of two parts (a bolt in its hole).

Alternative considered: assembly-wide `face_id`s from `list_faces`. It
would need ids that encode the component path and survive rebuilds; the
point form already works for mates.

`list_faces` gains `component` on an assembly and describes that
component's faces through the same path, every position in part
coordinates, each entry carrying `component`.

### D3. Materials per component

On an assembly, `set_study_material` applies the material with
`SetLibraryMaterialToAllBodiesByCompName` for the named component, or for
every component of `SolidManager` when `component` is omitted. The part's
re-create trick (pitfall #55) does not apply: an assembly study is never
re-created. The part document of a component is not changed.

### D4. Contacts (revised after the probe)

Planned: a `set_global_contact` tool over `SetGlobalContact`. The probe
showed `SetGlobalContact` reads back the new type (`GetGlobalContact`, two
out-parameters) but the solve still treats the components as bonded: a pin
carried 3 N of a 1000 N load and a bolt 11 N until local contact sets were
added. So there is no global tool; touching components stay bonded unless
`add_contact_set` says otherwise.

`add_contact_set` resolves both face groups, refuses groups on one
component, and calls `CreateContactSet(code, faces_a, faces_b, err)` with
code 0 no penetration, 1 bonded, 2 free (3 is refused, err 11). The type
reads back from `ContactSetType` as 0, 1 and 3 (the nonlinear enum's
numbering) and is reported by name. A frequency or buckling study refuses
any set but bonded: SOLIDWORKS solved a no-penetration set there to the
same frequency as bonded.

### D5. Connectors (revised after the probe)

`add_bolt_connector` calls `AddBoltConnector(0 standard with nut, head,
nut, err)` with the hole rim **edges**: the cylinders were refused with
err 11 (select edge). The tool takes a point on each rim and picks the
nearest edge of the hole face there (`GetClosestPointOn`, distance 0 in
the probe). Inside `BoltConnectorBeginEdit` / `EndEdit` it sets the shank
diameter, the optional head diameter, `PreLoadForceType` 0 (axial force)
with the preload, and the material; then reads them back (shank 10 mm,
head 15 mm derived).

Two solver dialogs block `RunAnalysis` otherwise, so the tool prevents
them:
- a zero preload ("Pre-load in at least one bolt connector is zero"):
  `preload_n` must be positive, 1 N by default;
- no local contact between the bolted parts ("Contact is not defined for
  bolt connectors"): the tool refuses a bolt when the study has no contact
  set between the head and nut components.

`add_pin_connector` calls `AddPinConnector(faces_a, faces_b, err)` on the
hole cylinders and sets `IncludeTypeWithKey` for `keyed`. SOLIDWORKS error
codes map to `invalid_input` with the enum's name.

### D6. Connector forces

`GetConnectorForces2(1, name, 0 SI, err)` returns 16 values per connector
location (a pin reports more locations; the first is used): shear x, y, z,
resultant; axial x, y, z, signed (tension positive); bending x, y, z,
resultant; torque x, y, z, signed. Units 0 are N and N·m (1 gives lbf).
Connectors are found in `GetLoadsAndRestraints` by type (bolt 36, pin 34).
`reaction_totals` already sums the per-node reaction rows correctly on an
assembly (1000.0 N on the bar and the bolted joint).

### D7. Code layout

A new `adapters/solidworks/simulation_assembly.py` holds the pure helpers
(face-item validation, contact and connector input checks, payload
builders) and `SolidWorksSimulationAssemblyMixin` (the four methods and the
connector-force reader). `simulation.py` keeps the shared flow and calls
into it for assembly faces, materials and results.

### D8. The mock

The mock gains assembly studies: components from its assembly state, faces
resolved on a canned block per component, contact sets
recorded per study, connectors recorded with their inputs, and
`connector_forces` that report the applied load on each bolt (axial) or
pin (shear), so the equilibrium shape is testable. Not engineering results.

## Risks / Trade-offs

- **Assembly-context faces.** If the Simulation calls refuse the faces
  `component_faces` returns, the fallback is selecting each face and
  passing the selection (with the SIMELEMENT hang of pitfall #54 in mind:
  only geometry is ever selected). The probe tries both first.
- **Unstable joints.** A bolted or pinned joint with free or no-penetration
  contact can be a mechanism; the solver may then open the "Excessive
  displacements" box (pitfall #54). The scenarios fix one component and
  key the pin; the skill tells agents to make every component held.
- **Solver dialogs.** Two more dialogs stop `RunAnalysis` on bolts (D5);
  the tool refuses the setups that raise them. Others may exist for setups
  the probe did not try.
- **A failed solve after a failed solve.** In phase A's live runs, the first
  solve after a failed one twice stopped on a bond error dialog and then
  returned 0 with no results; ten further solves of the same bars (five
  with an explicit bonded set) all passed. `run_study` now refuses to report
  success without results, so the agent sees the failure and runs again.
- **Mesh size.** Assemblies mesh slower than single parts; the live tests
  use small plates and the default mesh.
- **Material read-back.** Simulation cannot report a study's material name
  (phase 2), so per-component materials are confirmed by the result (the
  steel and aluminium bar), not by a read.

## Migration Plan

Additive. Part studies and existing calls behave as before. Rollback is
reverting the change.

## Open Questions

All settled by the probe (task 1.1,
`spikes/simulation/probe_assembly_simulation.py`, SOLIDWORKS 2025,
2026-12-03), each case in its own process:
1. **Component faces as entities.** Yes for `AddRestraint`, `AddForce3`,
   `CreateContactSet` and `AddPinConnector`; `AddBoltConnector` needs the
   hole rim edges (D5).
2. **Return shapes.** `GetGlobalContact(out type, out option)` (0 bonded
   by default); `GetConnectorForces2` as in D6; contact-set codes as in D4.
3. **Frequency and buckling.** Bonded bars: f₁ 104.803 Hz against 104.77
   (+0.03 %), buckling factor 43.19 against 43.18 (+0.02 %). A
   no-penetration set gave the same frequency (treated as bonded).
4. **Materials.** A new assembly study takes each part's material;
   `SetLibraryMaterialToAllBodiesByCompName(comp, "SOLIDWORKS Materials",
   name)` returns 0 and sticks: the steel and aluminium bar moved 0.009604
   mm against 0.009627 (-0.24 %), the reaction 1000.0 N.
5. **Bolt inputs.** The rim edges, a shank diameter and a positive preload,
   plus a contact set between the parts; then the lap joint solved in 8 s
   with no dialog and the bolt carried 1996.7 N against the prying lever's
   2000 N (-0.16 %); the reaction summed to 1000.0 N. A keyed pin with a
   free set carried 1000.0 N shear and 10.0 N·m bending.
