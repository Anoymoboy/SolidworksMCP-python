# Design

## Context

Phase 2 (`add-static-simulation`, archived 2026-11-14) gives the tools
below, all on solid or shell meshes:
- `create_study`, `set_study_material`, `add_fixture`, `add_load`,
  `add_remote_load`;
- `mesh_study`, `run_study`, `get_study_results`, `list_studies`.

`SimulationSession` in `adapters/solidworks/simulation.py` owns the add-in,
study lookup, face resolution and the marshalling helpers (`_variant`,
`_out_int`, `_out_double`, `_mesh`, `reaction_totals`). The weldment tools
already build frames: `add_structural_member` gives one solid body per
member.

## Evidence so far (spikes, 2026-11-11, on "Beam frame 2" in SW 2025)

What worked, through the server's own adapter (`spike_beam_adapter.py`,
in process):

- **Converting bodies to beams.** `study.SolidManager.GetComponentAt(0).GetSolidBodyAt(k).ConvertToBeamBody()`
  returns 0, and `study.BeamManager.BeamCount` grows by one. A body's name
  is `CWSolidBody.SolidBodyName` (`"SolidBody 1(Imported2)"`). A
  `CWBeamBody` has no name property, so it has to be matched by conversion
  order.
- **Editing a beam.** `BeamBeginEdit`, then:
  - `BeamType` = 1 for a truss, 0 for a beam;
  - `BeamTorsionalConstant` in m⁴ (27800 mm⁴ reads back as 2.78e-08);
  - `BeamShearY` / `BeamShearZ`;

  then `BeamEndEdit` returns 0.
- **Joints.** `BeamManager.GetJointGroup`, then `JointsBeginEdit`,
  `IncludeAllSelectedBeam = True`, `CalculateJoints`, and `JointsEndEdit`
  returns 0.
- **Fixtures on joints.** A joint is picked with
  `SelectByID2("", "SIMELEMENT", x, y, z, ...)`, which gives selection type
  79. `AddRestraint(0, [joint], NULL, err)` returns err 0. A fixture on a
  beam's end face fails with err 16.
- **A force on a beam.** `AddForce3(0, 2 beams, 2 plane, ..., Ucode 4, Comps [0,0,F,0,0,0], ..., [body], TopPlane, per_length, err)`
  returns err 0. The body comes from `IFace2.GetBody()` of a face on the
  member.
- **A force on a joint.** The same call with selection type 1 and the joint
  entity returns err 0. A face entity gives err 11.
- **Gravity.**
  - `AddGravity(TopPlane, err)` returns err 0.
  - `GravityBeginEdit`, `Unit = 0`, `SetGravitationalAcclerationValues(0, 0, -9.81)`
    and `GravityEndEdit` (0) read back as (0, 0, -9.81).
  - `ReverseDirectionNormalToPlane2` read back as True.
- **Mesh and solve.** The mesh is type 4 (beam), with 162 nodes and 159
  elements. `RunAnalysis` returns 0.
- **Results.**
  - `GetBeamMinMaxStress(component 0-3, 1, 3 N/mm², err)` returns
    `(node, min, node, max)`.
  - Component 0 gave 120.7, component 2 gave 139.0 and component 3 gave
    145.6 MPa, with component 1 (torsion) at about 0.
  - `GetMinMaxStress(von Mises)` gave 0.008 MPa on the beam mesh, which is
    meaningless; the phase 2 tool reports exactly that number today.

Open questions:

1. **Per-length force.** With `per_length = True`, a value of -500 gave a
   summed reaction of 500 N, not 500 N/m × 4 m = 2000 N. In the full frame
   the reaction came out 4689.7 N against 6189.7 N for the file's own study.
   The gap of 1500 N is exactly that shortfall. The variants that would tell
   why were never run: the units flag, a value of 0.5, and the non-uniform
   flags. The spike was stopped.
2. **Joint picking.** `SelectByID2` on a joint once left SOLIDWORKS in an
   interactive selection mode; pressing Escape freed it. That happened from
   a separate process. In process it returned at once, four times out of
   four. It is not known whether the joint group lists its joints
   (positions, entities) without a selection.
3. **The beam stress components.** Which of 0-3 is axial, bending 1,
   bending 2 and torsion, and which call gives the upper bound.
4. **Beam frame 2's expected answer.**
   - The file's own study gives 75.35 mm.
   - A 2D hand calculation of the measured geometry gives 35.8 mm.
   - The spike's partial setup gave 72.5 mm, with the per-length load
     short by 1500 N.

   Hand-checked benchmarks, not that file, are therefore the acceptance
   test.

Hazards found:
- `DeleteStudy` hangs on a study with fixtures. Tests close the scratch part
  without saving instead of deleting studies.
- Spikes run from a separate process hung several times. Probes therefore
  run in process, through `PyWin32Adapter._sim`, as `spike_beam_adapter.py`
  did.

## Goals / Non-Goals

**Goals:**
- A frame built by the weldment tools can be analysed from scratch through
  MCP tools: beams, trusses, joints, joint fixtures, beam and joint loads,
  gravity, solve, and beam stresses.
- Every number is checked against beam theory in a live test: a cantilever
  with a tip load and with a uniform load, a two-bar truss, and gravity on a
  frame.

**Non-Goals:**
- Joint end releases (pinned beam ends) and custom beam end connections.
- Beam section editing beyond the torsional constant and the shear factors.
  SOLIDWORKS takes the section from the weldment profile.
- Mixed solid-and-beam studies with contact or connectors between them. A
  mixed study is reported, not built specially.
- Non-uniform (table or equation) beam loads, beam moments and remote loads
  on joints.
- Buckling, frequency or nonlinear studies of frames.

## Decisions

### D1. Beams through a separate tool, not a `create_study` option

`set_study_beams` acts on a study that `create_study` already made, as the
API does: a static solid study is created, then its bodies are converted. A
separate tool can be called again to turn one body into a truss, and keeps
`create_study` unchanged.

*Alternative:* a `mesh_type: "beam"` argument on `create_study`. That would
convert every body with no way to change one later, and would still need a
second call for trusses.

### D2. Bodies named by body name or by a point on them

The reply lists the part's bodies by their SOLIDWORKS names. A point (mm)
resolves through phase 1's face lookup (`resolve_faces`) and then
`IFace2.GetBody()`, which is the route the spike proved.

Each `CWBeamBody` is matched to its body by conversion order. The adapter
records the order it converted the bodies in, because `CWBeamBody` has no
name. If the probe finds `GetBeamBodyMaterial` or another member that gives
the body, use that instead.

### D3. Joints get ids; picking avoids an interactive selection

Joints are listed with `joint_id`s and positions, read from the joint group
when the probe shows it lists them.

Otherwise the adapter picks a joint itself, all in process:
- `SelectByID2("", "SIMELEMENT", ...)` at each candidate position;
- the candidates are beam end points and member intersections, from the
  bodies' bounding vertices;
- `ClearSelection2` straight after each pick.

A selection that leaves SOLIDWORKS in an interactive mode is a known fault.
The probe must reproduce it or rule it out before the tools ship. If it can
be reproduced, the selection is followed by an Escape-equivalent
(`ClearSelection2` plus `SetSelectionMode` reset, as the probe finds) and a
live test pins it.

`joint_id` is `J<n>` in the order listed. Ids are valid until the joints are
recalculated; recalculating makes new ids, and the reply says so.

### D4. Per-length loads give the load the agent asked for

The tool takes N/m, the unit frame problems use, and guarantees that the
summed reaction equals `value` × the beam's length. Probe first:
- the `ForceBeginEdit` / `Unit` route;
- a value scaled by 1/1000 (N/mm);
- the non-uniform flags.

If none of them makes SOLIDWORKS apply the load per length, the adapter
applies the total: `value` × the beam length measured from the body. It sets
`per_length = False` and says so in the reply. Distributing a total force
uniformly along a straight beam is the same load.

The reply always gives `applied_total_n` per beam.

### D5. Results: beam stresses replace von Mises on beam elements

`get_study_results` reads the study's mesh type. For a beam mesh (type 4)
it calls `GetBeamMinMaxStress` for each component the probe identifies. It
reports `beam_stress_mpa` and leaves out `von_mises_mpa` and the factor of
safety, which are not meaningful for beam elements. Displacement and
reactions are read as today. A mixed study reports both.

### D6. Gravity as its own tool

`add_gravity` takes `direction` (a plane name), `reverse` and
`acceleration_m_s2`, and reads the vector back. It is not limited to beams;
solid studies gain gravity too.

A study holds one gravity load. A second call edits the existing one, so it
never adds a duplicate.

### D7. Code layout

The beam methods go in a new mixin, `adapters/solidworks/simulation_beams.py`
(`SolidWorksSimulationBeamMixin`), composed into `PyWin32Adapter` beside the
simulation mixin. They reuse `SimulationSession`.

`add_fixture` / `add_load` in `simulation.py` branch to helpers in the new
module when `joints` or `beams` is given. Pure helpers (validation, joint
matching, unit conversion, the results builder) are kept separate from the
COM code, so they can be unit tested at 100 % without fakes.

## Risks / Trade-offs

- **Joint selection may hang SOLIDWORKS.** The probe runs first, in process,
  with a timeout, and the user watching. The tools ship only once a route is
  proven not to hang in 10 consecutive picks.
- **Per-length loads may only work as totals.** The D4 fallback is exact
  for uniform loads on straight beams. A curved member would get its arc
  length, and the probe records whether SOLIDWORKS distributes along the
  arc.
- **Conversion order as identity.** If SOLIDWORKS reorders beams after an
  edit, the names would be wrong. Unit tests pin the matching, and the live
  test checks each beam's length against its body.
- **Beam frame 2 disagrees with the hand estimate.** The benchmark reproduction
  is recorded with both numbers and is not used as the pass mark. The
  beam-theory benchmarks are.

## Migration Plan

Additive. Existing studies and tool calls behave as before. Rollback is
reverting the change.

## Open Questions

Questions 1-3 in "Evidence so far" are settled by task group 1, and the
spec is amended if the answers change a decision. Question 4 is recorded,
not blocking.
