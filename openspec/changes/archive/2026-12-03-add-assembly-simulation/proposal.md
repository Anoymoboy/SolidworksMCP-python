# Proposal

## Why

Every simulation tool refuses anything but a part. Most real structures are
assemblies: plates bolted together, a bracket pinned to a frame, two parts
of different materials bonded end to end. To analyse them, an agent needs
studies on assemblies, a way to say how the components touch (bonded, or
in contact without bonding), and the fasteners that join them (bolts and
pins), with the forces those fasteners carry.

The Simulation type library (`cosworks.tlb`, read 2026-12-02) has the
calls:
- `ICWContactManager`: `SetGlobalContact` / `GetGlobalContact`
  (`swsContactType_e`: bonded, free, no penetration), `CreateContactSet`
  between source and target faces, `FindTouchingFacePairs`;
- `ICWLoadsAndRestraintsManager.AddBoltConnector` (`swsBoltType_e`; head,
  nut, shank diameter, preload, material on `ICWBoltConnector`) and
  `AddPinConnector` (concentric cylinders on two components;
  `ICWPinConnector` with key or retaining ring options), each with its own
  error codes;
- `ICWResults.GetConnectorForces2(step, name, units, err)`;
- `ICWSolidManager.SetLibraryMaterialToAllBodiesByCompName` for a
  component's material.

The mate tools already name an assembly face by its component instance name
and a point in that part's own coordinates (`FaceEdgeSelector.
component_faces`, measured on SOLIDWORKS 2026); the simulation tools use
the same convention.

No GitHub issue; this is phase 5 of the simulation roadmap in this fork,
after `list_faces`, static studies, beams and frames, and frequency and
buckling studies.

## What Changes

- **Studies on assemblies.** The simulation tools accept an active
  assembly as well as a part: `create_study`, `set_study_material`,
  `add_fixture`, `add_load`, `add_remote_load`, `add_gravity`,
  `mesh_study`, `run_study`, `get_study_results` and `list_studies`, for
  static, frequency and buckling studies. `set_study_beams` and
  `create_solid_copy` stay part-only.
- **Faces in an assembly.** On an assembly, each `faces` item is
  `{"component": "<instance name>", "point_mm": [x, y, z]}`, the point in
  that component's part coordinates, as `add_mate` takes it. `list_faces`
  gains `component`, to list one component's faces with points in the same
  coordinates.
- **Materials per component.** `set_study_material` gains `component`;
  omitted on an assembly, it sets every component.
- **Contacts.** Touching components are bonded (SOLIDWORKS' default). A
  new tool, `add_contact_set`, sets `bonded`, `no_penetration` or `free`
  between two groups of faces. (Planned: a `set_global_contact` tool too.
  The probe showed SOLIDWORKS reads a new global contact back but still
  solves the parts as bonded, so it is left out.)
- **Connectors.** Two new tools:
  - `add_bolt_connector`: a bolt with a nut between the hole rims of two
    components, with the shank diameter, optional head diameter, a preload
    (N; 1 N by default, as zero stops the solve in a dialog) and a library
    material (Alloy Steel by default). It needs a contact set between the
    two components (without one the solve stops in another dialog);
  - `add_pin_connector`: a pin through concentric holes of two components,
    optionally keyed (no rotation).
- **Results.** On an assembly, `get_study_results` adds
  `connector_forces`: each connector's shear and axial force (N) and
  bending moment and torque (N·m).
- **Listing.** `list_studies` reports the number of contact sets and of
  connectors.
- **Guidance.** The usage skill gains the assembly workflow; the catalog
  documents the three tools.

Not in this change: shrink fits, virtual walls, springs, bearings, rigid,
link and weld connectors; friction; contact pressure results; nonlinear
studies; editing or deleting contacts and connectors (create a new study).

No breaking changes: part studies behave as today.

## Capabilities

### New Capabilities
- `tools/assembly-simulation`: simulation studies on assemblies: component
  faces, per-component materials, global and pairwise contact, bolt and pin
  connectors, and connector forces.

### Modified Capabilities
- `tools/static-simulation`: "Simulation needs a part and the add-in"
  accepts assemblies; faces may be named by component and point;
  `set_study_material` takes `component`.
- `tools/face-inspection`: `list_faces` takes `component` on an assembly.
- `agents/usage-skill`: the cross-tool requirement adds the assembly
  workflow.

## Impact

- **Touches COM/adapter code.** New adapter methods on the base interface
  (`add_contact_set`, `add_bolt_connector`, `add_pin_connector`) and new parameters (`component` on
  `set_study_material` and `list_faces`). They run through the
  circuit-breaker and connection-pool wrappers, the mock adapter and a new
  `SolidWorksSimulationAssemblyMixin` in
  `adapters/solidworks/simulation_assembly.py`. The part gate
  (`_part_problem`) becomes a part-or-assembly gate for the simulation
  tools. All COM calls stay on the connect thread through
  `_handle_com_operation` and follow the phase 0 marshalling rules.
- Tools: `tools/simulation.py` gains three tools (235 → 238) and the new
  fields; `list_faces` in `tools/modeling.py` gains `component`; `tool_hints.py`, `support_levels.py`,
  `error_classifier.py`.
- Docs: the simulation catalog page, tool counts, API coverage 2.19, the
  pitfalls catalogue, and the usage skill.
- Tests: unit tests on the mock and fake COM objects, plus live tests on
  assemblies built with the existing part and assembly tools, checked
  against hand formulas and equilibrium.
