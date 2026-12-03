# Proposal

## Why

The simulation tools only build solid-mesh studies, so they cannot analyse a
frame. A weldment frame, built by the weldment tools, is meshed by SOLIDWORKS
as beams and trusses. Its distributed loads go along the beams, and its
stresses are beam stresses (axial, bending, torsional), not nodal von Mises.

The gap showed on the simulation benchmark style problem "Beam frame 2":
- Our tools could read the study that was already solved in that file, but
  could not build one.
- `get_study_results` reported its von Mises stress as 0.0097 MPa, which is
  meaningless for a beam mesh.

The spikes in `spikes/simulation/*beam*` (2026-11-11) showed that the
Simulation API can build a beam study through pywin32. They made one beam a
truss, set the section constants, loaded a beam, added gravity, meshed,
solved and read beam stresses.

The probe for this change (2026-11-14) then settled how supports can work:
- A new static study already treats a weldment member as a beam.
- The only API route to a joint is `SelectByID2(..., "SIMELEMENT", ...)`. On
  a weldment member it hung SOLIDWORKS in process on all 3 tries, new part
  or saved and reopened, until the part was closed by hand.
- No call in the Simulation type library lists or returns joints.
- `AddRestraint` refuses every other beam-end entity (end edges, err 16; the
  sketch end point, err 17).

Joint fixtures and joint point loads are therefore out of reach. A frame is
supported and point-loaded instead through small solid bodies it touches,
such as a base plate under a member end, using the existing face tools. That
makes the study mixed: beams for the members, solids for the blocks.

No GitHub issue; this is phase 3 of the simulation roadmap in this fork,
after `list_faces` (phase 1) and the static simulation tools (phase 2).

## What Changes

- **Beams in a study.** A new tool, `set_study_beams`, sets how bodies of
  the active static study are treated:
  - all bodies, or the ones named by body name or by a point on the body
    (mm);
  - `element`: `beam`, `truss`, or `solid` (turns a member back into a
    solid);
  - optionally, the torsional constant and the shear factors.

  It reports each body with its treatment and, for beams, its section
  values.
- **Supports and point loads through solid blocks.** The existing
  `add_fixture` and `add_load` on `faces` act on solid bodies the frame
  touches. A beam end that touches a solid face is connected to it, so the
  support or load reaches the frame. The probe must prove this connection
  before any tool is built.
- **Beam loads.** `add_load` accepts `beams` (beam names or mm points) in
  place of `faces`, for a force along a reference plane's normal:
  - a total force (N) or a force per unit length (N/m) with `per_length`;
  - applied so the summed reaction equals the load asked for;
  - the reply gives `applied_total_n` per beam.
- **Gravity.** A new tool, `add_gravity`: an acceleration (default 9.81
  m/s²) along a reference plane's normal, which the reply reads back.
- **Beam results.** On a study with beams, `get_study_results` reports beam
  stresses:
  - axial, bending in each direction and the worst case, each in MPa with
    its element;
  - displacement and reactions;
  - `von_mises_mpa` left out for the beams, rather than reported wrongly; a
    mixed study reports von Mises for its solid bodies.
- **Listing.** `list_studies` reports a study's body treatment as `beam` or
  `mixed` as well as `solid` and `shell`, plus its beam count.
- **Guidance.** The usage skill gains the frame workflow, and the
  simulation catalog page documents the tools.

Not in this change: fixtures and point loads on joints, and listing joints.

No breaking changes: a study without beams behaves exactly as today.

## Capabilities

### New Capabilities
- `tools/beam-simulation`: beam, truss and solid treatment of bodies, beam
  loads, gravity, mixed beam-and-solid supports, and beam results in linear
  static studies.

### Modified Capabilities
- `agents/usage-skill`: the cross-tool requirement adds the frame (beam)
  simulation workflow.

## Impact

- **Touches COM/adapter code.** New methods on the base adapter interface
  (`set_study_beams`, `add_gravity`) and new parameters on `add_load`
  (`beams`, `per_length`). These run through:
  - the circuit-breaker and connection-pool wrappers;
  - the mock adapter;
  - a new `SolidWorksSimulationBeamMixin` in
    `adapters/solidworks/simulation_beams.py`.

  The Simulation objects involved are `CWBeamManager`, `CWBeamBody`,
  `CWJoints` and `CWGravity`. They follow the phase 0 marshalling rules
  (ByRef `VARIANT`s, `VT_ARRAY|VT_VARIANT` entity arrays, flagged methods)
  and stay on the connect thread through `_handle_com_operation`. No code
  path selects a simulation element.
- Tools: `tools/simulation.py` gains two tools and the new input fields.
  `tool_hints.py`, `support_levels.py` (experimental) and
  `error_classifier.py` (invalid-input patterns for beam misuse) are
  updated.
- Docs: `docs/user-guide/tool-catalog/simulation.md`, tool counts, the API
  coverage page (2.19), the pitfalls catalogue, and the usage skill.
- Tests: unit tests on the mock and on fake COM objects, plus live tests on
  frames built by the weldment tools and checked against beam theory.
