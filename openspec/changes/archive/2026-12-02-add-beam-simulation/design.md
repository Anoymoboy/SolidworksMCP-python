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

Live, 2026-12-02, solid-support probe (`probe_beam_benchmarks.py solid*`,
task 1.2): the 1.5 sch 40 pipe cantilever (ro 24.13, ri 20.447 mm,
I = 128 988 mm⁴, Plain Carbon Steel) on a 100 × 100 × 10 mm plate at x = 0,
with a 60 × 60 × 10 mm block on the tip, both separate bodies. Plate's far
face fixed through `add_fixture`; tip loads through `add_load` on the
block's face. Every study meshed as mixed (mesh type 3), one beam and two
solids, and solved in about 2 s.

- **Without a joint step the beam is not connected.** `create_study` alone:
  the summed reaction was 0 N, displacements about 3 × 10¹¹ mm, and the
  solver opened a modal "Excessive displacements detected" box (Yes / No /
  Cancel) that blocked `RunAnalysis` until a person clicked No (30 min).
- **With the joint step it is.** `GetJointGroup` → `JointsBeginEdit`,
  `IncludeAllSelectedBeam = True`,
  `IncludeTreatAsJointForClearanceLessThan = True` (put-only), then
  `CalculateJoints` (returns None) and `JointsEndEdit` (0). Results against
  hand values:

  | Case (L) | Reaction | Deflection | Beam stress |
  |---|---|---|---|
  | 1000 N on the tip block (1.0 m) | 1000.004 N | 12.86 vs 12.31 mm (+4.5 %) | 188.94 vs 187.07 MPa (+1.0 %) |
  | 1000 N on the tip block (1.5 m) | 999.99 N | 42.74 vs 41.53 mm (+2.9 %) | 282.48 vs 280.6 MPa (+0.7 %) |
  | 2000 N total along the beam (1.5 m) | 2000.006 N | 31.80 vs 31.15 mm (+2.1 %) | 280.61 vs 280.6 MPa |
  | 1000 N axial on the tip block (1.5 m) | 1000.0 N | 0.0141 vs 0.0138 mm | 1.9388 vs 1.9388 MPa (P/A) |
  | Gravity only (1.5 m) | 69.606 N = 7.0954 kg × 9.81 | — | — |

  The deflection excess is the plate's give plus the block past the tip;
  every case is inside D3's 5 %. Whether `CalculateJoints` alone (without
  the clearance flag) is enough was not tried: the adapter sets both.
- **Per-length.** `AddForce3` with the per-length flag applies the value as
  a total: 2000 with the flag gave 2000 N on a 1.5 m beam, identical to the
  flag off (on the 1 m beam the two cannot be told apart). A value / 1000
  gave 2 N. The non-uniform flags kept the 2000 N total with a different
  distribution (8.75 mm against 9.53 mm on 1 m). D4's fallback is taken.
- **Beam stress components.** Component 1 and component 3 matched M·c/I
  under bending (1 and 3 equal: bending 1 and worst case); under a pure
  axial load components 0 and 3 matched P/A, with P/A computed on the
  profile's own circular area (515.78 mm²), not volume / length. Component
  0 also read ±192 MPa under pure bending, so it is not a clean axial
  stress there; the tools report component 3 as the worst case and label
  0-2 as SOLIDWORKS names them, without hand claims.
- **Gravity vector.** `SetGravitationalAcclerationValues(x, y, z)` is in the
  reference plane's axes, the third value along its normal: (0, 0, -9.81) on
  Top Plane pulled down Y; (0, -9.81, 0) pulled along model +Z. The reaction
  counts every body, solids included.
- **Conversion.** `CWBeamBody.ConvertToSolidBody()` (returns None) took the
  study to 0 beams and 3 solids; `ConvertToBeamBody()` on the pipe's solid
  (returns 0) brought 1 beam back, and the study then solved as before.
  Solid body names carry the feature: `SolidBody 1(pipe 1.5 sch 40(1))`,
  `SolidBody 2(Boss-Extrude1)`.

Open questions:

1. **Per-length force.** With `per_length = True`, a value of -500 gave a
   summed reaction of 500 N, not 500 N/m × 4 m = 2000 N. In the full frame
   the reaction came out 4689.7 N against 6189.7 N for the file's own study.
   The gap of 1500 N is exactly that shortfall. The variants that would tell
   why were never run: the units flag, a value of 0.5, and the non-uniform
   flags. The spike was stopped. Settled 2026-12-02: the flag gives a
   total; see the solid-support probe.
2. **Joint picking.** Settled 2026-11-14: ruled out. See the probe above;
   D3 replaces joints with solid supports.
3. **The beam stress components.** Named by `swsBeamStressComponent_e`
   (above). Settled 2026-12-02 for components 1 and 3; see the probe.
4. **Beam frame 2's expected answer.**
   - The file's own study gives 75.35 mm.
   - A 2D hand calculation of the measured geometry gives 35.8 mm.
   - The spike's partial setup gave 72.5 mm, with the per-length load
     short by 1500 N.

   Hand-checked benchmarks, not that file, are therefore the acceptance
   test. Recorded 2026-12-02 (task 5.2, through the tools only): 78.2 mm,
   reaction 6212.8 N against 6210.7 N of loads and weight. The +3.8 % over
   the file's study is the blocks' give, as on the cantilevers (+2 to
   +4.5 %); the file fixes and loads its joints directly. The 2D estimate
   leaves out the out-of-plane cross beam's twist on the main beam, the
   likeliest reason it is about half; both 3D results agree with each
   other. The cable is a slender beam,
   not a truss: a truss end does not connect to block A, the study was a
   mechanism and the iterative solver ran 2.5 hours without finishing or
   showing the modal box.
5. **Beam-to-solid connection.** Whether a beam end touching a solid body's
   face is connected to it in a mixed study, with or without
   `IncludeTreatAsJointForClearanceLessThan`, and how much give the
   connection adds to a cantilever's tip deflection. Settled 2026-12-02:
   connected once joints are recalculated with the clearance flag; +2 to
   +4.5 % deflection.

Hazards found:
- `DeleteStudy` hangs on a study with fixtures. Tests close the scratch part
  without saving instead of deleting studies.
- Spikes run from a separate process hung several times. Probes therefore
  run in process, through `PyWin32Adapter._sim`, as `spike_beam_adapter.py`
  did.
- `SelectByID2(..., "SIMELEMENT", ...)` on a weldment member's joint hangs
  SOLIDWORKS even in process (3 of 3). No code path in this change selects a
  simulation element.
- An unstable study (nothing connected) opens a modal "Excessive
  displacements detected" box from the solver (`star.exe`) and `RunAnalysis`
  waits on it indefinitely. The joint step prevents the common cause; the
  tools must still not leave an unconnected frame to the solver.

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

Each body is matched to its beam by name, not order (probe,
`spikes/simulation/probe_beam_mapping.py`, 2026-12-02):
`BeamManager.GetBeamBodyByName(<CWSolidBody.SolidBodyName>)` returns the
beam for a body that is a beam and None for a solid one, without changing
anything. (`CWBeamBody.BeamBodyName` still raises when read.) The study
lists every body in `SolidManager` whatever its treatment, so the reply
reads each body's treatment that way. A body converted back to a beam is
appended to the beam list; the plate can be converted too
(`ConvertToBeamBody` 0, back with `ConvertToSolidBody`).

A study body's name wraps the part body's: `SolidBody 1(pipe 1.5 sch
40(1)[2])` for the part body `pipe 1.5 sch 40(1)[2]`. The tools name bodies
by the part body's name (what `IFace2.GetBody().Name` gives for a point)
and accept either form.

`bodies: "all"` means the structural members (part bodies with a
`WeldMemberFeat` feature) plus any body already treated as a beam, so a
support block stays solid unless it is named. An imported frame, whose
bodies have no weldment feature, names its bodies.

### D3. Supports and point loads through solid blocks

The frame is supported and point-loaded through solid bodies it touches,
not through joints:
- the agent builds a block with the existing tools, for example a base plate
  under a member end (`create_extrusion` with `merge_result: false`);
- the block stays solid in the study, the members become beams, and the
  study is mixed;
- `add_fixture` and `add_load` on the block's faces work as today.

Settled by the probe (2026-12-02): a beam end touching a solid face is
connected once the study's joints are recalculated with
`IncludeTreatAsJointForClearanceLessThan`; without that step nothing is
connected. `set_study_beams`, `add_fixture` and `add_load` on a study with
beams therefore recalculate joints (with the flag) before they return, and
`mesh_study` and `run_study` (when it meshes) do so before meshing:
recalculating joints discards the mesh (live, 2026-12-02: `RunAnalysis` then
returns 23, MeshNotFound). Tip deflection came within
+2.1 to +4.5 % of beam theory; the 5 % target stands.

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

Settled (2026-12-02): none does; the flag applies the value as a total.
The adapter applies the total: `value` × the beam length measured from the body. It sets
`per_length = False` and says so in the reply. Distributing a total force
uniformly along a straight beam is the same load.

The reply always gives `applied_total_n` per beam.

The length is measured from the part body: its long axis from
`GetMassProperties` (the smallest principal moment) and its extent along
that axis from two `GetExtremePoint` calls. On a straight member with square
ends this is its length (1500.0 mm live, 2026-12-02); on a mitred member it
is the longest fibre, slightly more than the centreline. Curved members are
out of scope.

### D5. Results: beam stresses replace von Mises on beam elements

`get_study_results` reads the study's mesh type and body treatments. For
beams it calls `GetBeamMinMaxStress` for components 0-3 (axial, bending 1,
bending 2, worst case). A study of beams and trusses only reports
`beam_stress_mpa` and leaves out `von_mises_mpa` and the factor of safety,
which are not meaningful for beam elements. A mixed study reports both, with
von Mises labelled as the solid bodies' stress. Displacement and reactions
are read as today. Settled 2026-12-02: component 0 ("axial") is the normal stress
along the axis at the fibre it reports - P/A under an axial load, M·c/I
under bending - and is labelled so.

### D6. Gravity as its own tool

`add_gravity` takes `direction` (a plane name), `reverse` and
`acceleration_m_s2`, and reads the vector back. The vector is in the
plane's axes: the adapter sets (0, 0, ∓g), the third value along the
plane's normal (probe, 2026-12-02). It is not limited to beams;
solid studies gain gravity too.

A study holds one gravity load. A second call replaces the existing one, so
it never adds a duplicate. Settled live (2026-12-02): editing the listed
gravity throws (`SetReferenceEntity`, RPC_E_SERVERFAULT), so the adapter
deletes it by name and adds a new one; `replaced` says so.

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

- **Beams may not connect to solids.** Settled: they do, after the joint
  step. If a frame is left unconnected anyway, the solver's modal box
  blocks `run_study`; the joint step runs before every solve to prevent it.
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
