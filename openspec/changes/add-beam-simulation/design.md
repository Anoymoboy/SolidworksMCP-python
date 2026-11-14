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
  beam's end face fails with err 16. (On Beam frame 2 only. The same pick
  hangs on weldment members; see the 2026-11-14 probe below.)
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

From the Simulation type library (`Simulation\cosworks.tlb`, read offline
2026-11-14, no SOLIDWORKS call):

- `CWBeamBody.BeamBodyName` exists in the type library, and so does
  `CWBeamManager.GetBeamBodyByName`. Live, reading the name raised (below),
  as `GetIDsOfNames("BeamBodyName")` failed in the 2026-11-11 spike.
- `ICWJoints` has no call that lists or returns joints. Its members are
  `CalculateJoints`, `DeleteJoint(joint)`, `InsertBeamEntity`,
  `RemoveBeamEntityAt`, the edit pair and display settings. A joint entity
  therefore has to come from somewhere else.
- `swsBeamStressComponent_e` is 0 axial, 1 bending in local direction 1, 2
  bending in local direction 2, 3 worst case. The spike's "1 = torsion" was
  wrong: component 1 was about 0 because the load bent the beam in direction 2.
  `swsBeamStressType_e` carries torsional (3) and worst case (4).
- The `AddForce3` parameter names are (ForceType, SelectionType, RefDirType,
  InterpolationMode, DistPercentageOpt, NumOfRows, DistValue, ForceValue,
  NonUniformLoading, NULoadingOnBeam, NonUniformLoadDistDef,
  NonUniformLoadDistType, Ucode, TorqueNFVal, Comps, FlipOrigin,
  IsCurvedBeam, DispArray, RefGeom, PerUnitLength, ErrorCode).
  `swsBeamNonUniformLoadDef_e` is 0 total load, 1 central load, 2 table.
- `GetMinMaxFactorOfSafetyWithDetailSettings` has `BCombinedStressOnBeams`,
  so a beam factor of safety may be available after all (not in scope).

Live, 2026-11-14: a `SelectByID2("", "SIMELEMENT", ...)` pick on a freshly
calculated joint hung SOLIDWORKS **in process**. It stayed busy on one core
and refused COM calls until the part was closed by hand.

Live, 2026-11-14, no selection (`probe_beam_benchmarks.py members`, on a
1000 mm 1.5 sch 40 pipe member):
- `ConvertToBeamBody` returned 1, not 0: a new static study already treats
  the weldment member as a beam (`BeamType` 0).
- `BeamBodyName` raised when read; `GetBeamBodyByName` was not reached.
- `AddRestraint` refused every non-joint entity at the beam end: the end
  edges (err 16), the 3D sketch end point (err 17). The body has no
  vertices there. Neither code is in `swsRestraintError_e`.
- No interface in the type library returns a joint: not `ICWJoints`, the
  beam manager, a beam, or any load. `SelectByID2` SIMELEMENT is the only
  route to a joint entity.

Live, 2026-11-14, one guarded pick (`probe_beam_benchmarks.py pick`): the
same fresh weldment-member study, then `ViewZoomtofit2`, `GraphicsRedraw2`,
a 2 s pause and a `GetTitle` check (answered), then one
`SelectByID2("", "SIMELEMENT", 0, 0, 0, ...)`. It never returned, and
SOLIDWORKS again sat on one core refusing COM. The redraw and pause make no
difference. The only picks that have ever returned were on Beam frame 2: a
saved file whose bodies were imported and converted explicitly
(`ConvertToBeamBody` 0).

Live, 2026-11-14, saved-file pick (`pick --saved`): the cantilever saved to
disk, closed and reopened before the study. The pick hung the same way.
Saving is not the difference. What Beam frame 2 had and this does not:
imported bodies (no weldment feature) that the study treats as solids until
`ConvertToBeamBody` returns 0. A weldment member that a study treats as a beam
from the start hangs on every pick tried (3 of 3).

Open questions:

1. **Per-length force.** With `per_length = True`, a value of -500 gave a
   summed reaction of 500 N, not 500 N/m × 4 m = 2000 N. In the full frame
   the reaction came out 4689.7 N against 6189.7 N for the file's own study.
   The gap of 1500 N is exactly that shortfall. The variants that would tell
   why were never run: the units flag, a value of 0.5, and the non-uniform
   flags. The spike was stopped.
2. **Joint picking.** Settled 2026-11-14: ruled out. See the probe above;
   D3 replaces joints with solid supports.
3. **The beam stress components.** Named by `swsBeamStressComponent_e`
   (above). Still to confirm live against M·c/I and a pure axial load.
4. **Beam frame 2's expected answer.**
   - The file's own study gives 75.35 mm.
   - A 2D hand calculation of the measured geometry gives 35.8 mm.
   - The spike's partial setup gave 72.5 mm, with the per-length load
     short by 1500 N.

   Hand-checked benchmarks, not that file, are therefore the acceptance
   test.
5. **Beam-to-solid connection.** Whether a beam end touching a solid body's
   face is connected to it in a mixed study, with or without
   `IncludeTreatAsJointForClearanceLessThan`, and how much give the
   connection adds to a cantilever's tip deflection.

Hazards found:
- `DeleteStudy` hangs on a study with fixtures. Tests close the scratch part
  without saving instead of deleting studies.
- Spikes run from a separate process hung several times. Probes therefore
  run in process, through `PyWin32Adapter._sim`, as `spike_beam_adapter.py`
  did.
- `SelectByID2(..., "SIMELEMENT", ...)` on a weldment member's joint hangs
  SOLIDWORKS even in process (3 of 3). No code path in this change selects a
  simulation element.

## Goals / Non-Goals

**Goals:**
- A frame built by the weldment tools can be analysed from scratch through
  MCP tools: beams, trusses, supports and point loads through solid blocks,
  beam loads, gravity, solve, and beam stresses.
- Every number is checked against beam theory in a live test: a cantilever
  with a tip load and with a uniform load, a two-bar truss, and gravity on a
  frame.

**Non-Goals:**
- Fixtures and point loads on joints, and listing joints. The only API route
  to a joint hangs SOLIDWORKS on weldment members.
- Joint end releases (pinned beam ends) and custom beam end connections.
- Beam section editing beyond the torsional constant and the shear factors.
  SOLIDWORKS takes the section from the weldment profile.
- Contact sets or connectors between beams and solids. The connection where
  a beam end touches a solid is the one SOLIDWORKS makes itself.
- Non-uniform (table or equation) beam loads and beam moments.
- Buckling, frequency or nonlinear studies of frames.

## Decisions

### D1. Beams through a separate tool, not a `create_study` option

`set_study_beams` acts on a study that `create_study` already made, as the
API does. A new static study already treats weldment members as beams
(`ConvertToBeamBody` returns 1 on them); other bodies stay solid until
converted. A separate tool can be called again to turn one body into a truss
or back into a solid (`ConvertToSolidBody`), and keeps `create_study`
unchanged.

*Alternative:* a `mesh_type: "beam"` argument on `create_study`. That would
give no way to change one body later, and would still need a second call for
trusses.

### D2. Bodies named by body name or by a point on them

The reply lists the part's bodies by their SOLIDWORKS names
(`CWSolidBody.SolidBodyName`). A point (mm) resolves through phase 1's face
lookup (`resolve_faces`) and then `IFace2.GetBody()`, which is the route the
spike proved.

Each `CWBeamBody` is matched to its body by order: `BeamBodyName` is in the
type library but raised when read live. The adapter records the order of the
solid bodies that became beams, and the live test checks each beam's length
against its body.

### D3. Supports and point loads through solid blocks

The frame is supported and point-loaded through solid bodies it touches,
not through joints:
- the agent builds a block with the existing tools, for example a base plate
  under a member end (`create_extrusion` with `merge_result: false`);
- the block stays solid in the study, the members become beams, and the
  study is mixed;
- `add_fixture` and `add_load` on the block's faces work as today.

The probe (task 1.2) must show that SOLIDWORKS connects a beam end to the
solid face it touches, and how far a plate-fixed cantilever's tip
deflection is from P·L³/(3EI). The spec allows 5 %; the probe confirms that
or the spec is amended.

`add_fixture` / `add_load` on `faces` of a body that is a beam fails with
`invalid_input` and says to use a solid block or `beams`.

*Fallback, if the probe shows no connection:* the frame is meshed as solids
with today's tools, and this change shrinks to gravity, guidance on solid
frames, and beam loads only where a solid support is not needed. The change
is re-planned before group 2.

*Rejected:* picking joints with `SelectByID2` (hangs); an imported-body copy
of the frame, on which picks once returned (unproven, and it changes the
agent's part); fixing beam end edges or sketch points (refused, err 16 and
17).

### D4. Per-length loads give the load the agent asked for

The tool takes N/m, the unit frame problems use, and guarantees that the
summed reaction equals `value` × the beam's length. Probe first:
- the `ForceBeginEdit` / `Unit` route;
- a value scaled by 1/1000 (N/mm);
- the non-uniform flags (`NULoadingOnBeam` with `NonUniformLoadDistDef` 0,
  total load).

If none of them makes SOLIDWORKS apply the load per length, the adapter
applies the total: `value` × the beam length measured from the body. It sets
`per_length = False` and says so in the reply. Distributing a total force
uniformly along a straight beam is the same load.

The reply always gives `applied_total_n` per beam.

### D5. Results: beam stresses replace von Mises on beam elements

`get_study_results` reads the study's mesh type and body treatments. For
beams it calls `GetBeamMinMaxStress` for components 0-3 (axial, bending 1,
bending 2, worst case). A study of beams and trusses only reports
`beam_stress_mpa` and leaves out `von_mises_mpa` and the factor of safety,
which are not meaningful for beam elements. A mixed study reports both, with
von Mises labelled as the solid bodies' stress. Displacement and reactions
are read as today.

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

`add_load` in `simulation.py` branches to helpers in the new module when
`beams` is given, and `add_fixture` / `add_load` check that `faces` are not
on a beam. Pure helpers (validation, unit conversion, the results builder)
are kept separate from the COM code, so they can be unit tested at 100 %
without fakes.

## Risks / Trade-offs

- **Beams may not connect to solids.** Task 1.2 settles it before any tool
  is built; D3's fallback re-plans the change.
- **The block adds give.** A plate is not a perfect clamp, so the cantilever
  targets allow 5 % rather than 2 %. Reactions, which do not depend on
  stiffness, keep 0.5 %.
- **Per-length loads may only work as totals.** The D4 fallback is exact
  for uniform loads on straight beams. A curved member would get its arc
  length, and the probe records whether SOLIDWORKS distributes along the
  arc.
- **Order as identity.** If SOLIDWORKS reorders beams after an edit, the
  names would be wrong. Unit tests pin the matching, and the live test
  checks each beam's length against its body.
- **Benchmark problems name joints.** Beam frame 2 fixes joints A and B and loads
  joint C, which the tools cannot do. Its reproduction uses blocks at A, B
  and C and is recorded next to the file's own answer, not used as the pass
  mark.

## Migration Plan

Additive. Existing studies and tool calls behave as before. Rollback is
reverting the change.

## Open Questions

Questions 1, 3 and 5 in "Evidence so far" are settled by task group 1, and
the spec is amended if the answers change a decision. Question 2 is settled.
Question 4 is recorded, not blocking.
