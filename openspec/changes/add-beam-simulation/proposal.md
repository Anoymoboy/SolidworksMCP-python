# Proposal

## Why

The simulation tools only build solid-mesh studies, so they cannot analyse a
frame. A weldment frame, built by the weldment tools, is meshed by SOLIDWORKS
as beams and trusses joined at joints. Its fixtures and point loads go on
those joints, and its distributed loads go along the beams. Its stresses are
beam stresses (axial, bending, torsional), not nodal von Mises.

The gap showed on the simulation benchmark style problem "Beam frame 2":
- Our tools could read the study that was already solved in that file, but
  could not build one.
- `get_study_results` reported its von Mises stress as 0.0097 MPa, which is
  meaningless for a beam mesh.

The spikes in `spikes/simulation/*beam*` (2026-11-11) showed that the
Simulation API can build a beam study through pywin32. They converted the
bodies to beams, made one a truss, set the section constants, calculated
joints, fixed two joints, loaded a beam and a joint, added gravity, meshed,
solved and read beam stresses. Two calls did not behave as named:
- A beam force with the per-unit-length flag set applied its value as a
  total (500 N, not 500 N/m × 4 m).
- Selecting a joint by its coordinates once left SOLIDWORKS in an
  interactive mode, until someone pressed Escape.

This change turns those findings into tools, after a short probe settles the
two open calls against hand-calculated beams.

No GitHub issue; this is phase 3 of the simulation roadmap in this fork,
after `list_faces` (phase 1) and the static simulation tools (phase 2).

## What Changes

- **Beams in a study.** A new tool, `set_study_beams`, treats bodies of the
  active static study as beams or trusses. It covers:
  - all bodies, or the ones named by body name or by a point on the body
    (mm);
  - optionally, the torsional constant and the shear factors;
  - recalculating the joints.

  It reports each beam with its type and section values, and each joint
  with an id and its position in mm.
- **Joints.** A new read-only tool, `list_beam_joints`, lists the study's
  joints: each one's id, its position in mm and the beams that meet there.
- **Fixtures on joints.** `add_fixture` accepts `joints` (joint ids or mm
  points) in place of `faces` on a beam study: fixed or immovable.
- **Beam loads.** `add_load` accepts `beams` (beam names or mm points) or
  `joints` in place of `faces`:
  - a force along a reference plane's normal;
  - on beams, either a total force (N) or a force per unit length (N/m),
    applied so the summed reaction equals the load SOLIDWORKS was asked for.
- **Gravity.** A new tool, `add_gravity`: an acceleration (default 9.81
  m/s²) along a reference plane's normal, which the reply reads back.
- **Beam results.** On a study with beams, `get_study_results` reports beam
  stresses:
  - axial, bending in each direction, torsional, and the worst case
    (axial + bending), each in MPa with its element;
  - displacement and reactions;
  - `von_mises_mpa` left out, rather than reported wrongly.
- **Listing.** `list_studies` reports a study's body treatment as `beam` or
  `mixed` as well as `solid` and `shell`, plus its beam and joint counts.
- **Guidance.** The usage skill gains the frame workflow, and the
  simulation catalog page documents the tools.

No breaking changes: a study without beams behaves exactly as today.

## Capabilities

### New Capabilities
- `tools/beam-simulation`: beam and truss bodies, joints, joint fixtures,
  beam and joint loads, gravity, and beam results in linear static studies.

### Modified Capabilities
- `agents/usage-skill`: the cross-tool requirement adds the frame (beam)
  simulation workflow.

## Impact

- **Touches COM/adapter code.** New methods on the base adapter interface
  (`set_study_beams`, `list_beam_joints`, `add_gravity`) and new parameters
  on `add_fixture` / `add_load` (`joints`, `beams`, `per_length`). These run
  through:
  - the circuit-breaker and connection-pool wrappers;
  - the mock adapter;
  - `SolidWorksSimulationMixin` (`adapters/solidworks/simulation.py`, or a
    new `simulation_beams.py` mixin if that file grows past its size).

  The Simulation objects involved are `CWBeamManager`, `CWBeamBody`,
  `CWJointGroup` and `CWGravity`. They follow the phase 0 marshalling rules
  (ByRef `VARIANT`s, `VT_ARRAY|VT_VARIANT` entity arrays, flagged methods)
  and stay on the connect thread through `_handle_com_operation`. Joint
  selection is the risky call: see the design.
- Tools: `tools/simulation.py` gains three tools and the new input fields.
  `tool_hints.py`, `support_levels.py` (experimental) and
  `error_classifier.py` (invalid-input patterns for beam/joint misuse) are
  updated.
- Docs: `docs/user-guide/tool-catalog/simulation.md`, tool counts, the API
  coverage page (2.19), the pitfalls catalogue, and the usage skill.
- Tests: unit tests on the mock and on fake COM objects, plus live tests on
  frames built by the weldment tools and checked against beam theory.
