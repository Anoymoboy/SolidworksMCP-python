# Spec Delta

## Purpose

Lets an agent analyse a frame (such as a weldment built by the weldment
tools) in a linear static study. Its bodies are treated as beams or trusses
joined at joints. Fixtures and point loads go on joints, distributed loads
go along beams, gravity acts on the whole frame, and the results are beam
stresses, all in N, N/m, MPa and mm.

## ADDED Requirements

### Requirement: set_study_beams treats bodies as beams or trusses

`set_study_beams` SHALL treat bodies of a static study as beams or trusses
through the adapter method `set_study_beams`:
- `bodies` is `"all"` (the default), or a list of body names or mm points
  on a body;
- `element` is `beam` (the default) or `truss`;
- `torsional_constant_mm4`, `shear_factor_y` and `shear_factor_z` are
  optional section values.

Joints SHALL be recalculated afterwards. The reply SHALL list:
- every beam, with its body name, its element type and the section values
  SOLIDWORKS reports;
- every joint, with its `joint_id` and position in mm.

Calling it again on bodies that are already beams SHALL change their
element type or section values without converting them again.

#### Scenario: A frame becomes beams

- **WHEN** an agent creates a static study on a part with three structural
  members and calls `set_study_beams` with no arguments
- **THEN** the reply lists three beams of type `beam` and every joint where
  the members meet or end, each joint with a position in mm

#### Scenario: A cable is a truss

- **WHEN** the agent then calls `set_study_beams` with the cable body's
  name, `element: "truss"`
- **THEN** that body reads back as `truss` and the other two stay `beam`

#### Scenario: Section values

- **WHEN** an agent sets `torsional_constant_mm4: 27800` and shear factors
  of 1 on a beam
- **THEN** the reply reads back 27800 mm⁴ and 1.0 for that beam

#### Scenario: A body that is not in the part

- **WHEN** `bodies` names a body the part does not have, or a point that is
  on no body
- **THEN** the call fails with `invalid_input` naming it, and no body is
  converted

### Requirement: list_beam_joints lists the study's joints

`list_beam_joints` SHALL be a read-only tool returning, for each joint of
the study:
- its `joint_id`, stable while the joints are not recalculated;
- its position in mm;
- the names of the beams that meet there.

A study without beams SHALL return an empty list and say so in the message.

#### Scenario: Joints of an L frame

- **WHEN** two members meet at a corner and each has a free end
- **THEN** three joints are listed, and the corner joint names both beams

### Requirement: Fixtures and loads on joints

On a study with beams:
- `add_fixture` SHALL accept `joints` (joint ids or mm points) in place of
  `faces`, with `fixture_type` `fixed` or `immovable`;
- `add_load` SHALL accept `joints` for a force along a reference plane's
  normal.

A point SHALL resolve to the nearest joint within 1 mm. The call SHALL fail
with `invalid_input` when no joint is that close, adding nothing. Giving
both `faces` and `joints` SHALL fail with `invalid_input`. Picking a joint
SHALL NOT leave SOLIDWORKS in an interactive selection mode.

#### Scenario: A cantilever fixed at a joint

- **WHEN** a 1000 mm straight member is fixed at its joint at x = 0 and
  loaded with 1000 N downward at its joint at x = 1000
- **THEN** the solved tip deflection is within 2 % of P·L³ / (3·E·I) for
  the member's section and material

#### Scenario: No joint at the point

- **WHEN** a point is 50 mm from every joint
- **THEN** the call fails with `invalid_input`, giving the nearest joint and
  its distance

#### Scenario: A face on a beam study

- **WHEN** `add_fixture` gives `faces` on a body that is a beam
- **THEN** the call fails with `invalid_input` and says that beams take
  `joints`

### Requirement: Forces along beams

`add_load` SHALL accept `beams` (beam names or mm points on them) in place
of `faces`, for a force along a reference plane's normal:
- `per_length: false` (the default): `value` is the total force in N on
  each beam;
- `per_length: true`: `value` is in N/m, and each beam carries `value` ×
  its length.

The summed reaction of a solved study SHALL equal the loads applied,
whichever way SOLIDWORKS stores a per-length force. The reply SHALL give the
total force applied to each beam in N.

#### Scenario: A uniform load on a cantilever

- **WHEN** a 1000 mm cantilever, fixed at one joint, takes 2000 N/m downward
  with `per_length: true`
- **THEN** the reply says 2000 N was applied, the summed vertical reaction
  is 2000 N within 0.5 %, and the tip deflection is within 2 % of
  w·L⁴ / (8·E·I)

#### Scenario: A total force on a beam

- **WHEN** 3400 N is applied to a beam with `per_length: false`
- **THEN** the summed reaction rises by 3400 N within 0.5 %

### Requirement: add_gravity adds gravity

`add_gravity` SHALL add gravity to a study:
- `direction` is a reference plane's name; gravity acts along its normal;
- `reverse` flips it;
- `acceleration_m_s2` is the size (default 9.81).

The reply SHALL read back the acceleration vector SOLIDWORKS stored, in
m/s². A study SHALL hold at most one gravity load; a second call SHALL
replace the first and say so. Gravity SHALL work on solid and beam studies
alike.

#### Scenario: Gravity on a frame

- **WHEN** gravity of 9.81 m/s² acts downward on a frame of mass m with no
  other load
- **THEN** the summed reaction is m × 9.81 N within 0.5 %

### Requirement: Beam results

On a solved study with beams, `get_study_results` SHALL report:
- the displacement range, as today;
- the summed reactions;
- `beam_stress_mpa`: axial, bending in direction 1, bending in direction 2,
  torsional, and upper bound (axial + bending), each with its minimum and
  maximum and the element where each occurs.

It SHALL leave `von_mises_mpa` and the factor of safety out for beam
elements, and say in the message that the stresses are beam stresses. A
mixed study SHALL report both sets.

#### Scenario: Bending stress of a cantilever

- **WHEN** the 1000 N tip-loaded cantilever is solved
- **THEN** the maximum upper-bound beam stress is within 3 % of M·c / I,
  with M = 1000 N × 1000 mm and c the section's extreme fibre distance

#### Scenario: A solid study is unchanged

- **WHEN** a study without beams is read
- **THEN** the payload is the same as before this change, with no
  `beam_stress_mpa`

### Requirement: Listing shows beams

`list_studies` SHALL report each study's `body_treatment` as `solid`,
`shell`, `beam` or `mixed`, with `beam_count` and `joint_count` when the
study has beams.

#### Scenario: A beam study is listed

- **WHEN** a study holds three beams and four joints
- **THEN** its entry has `body_treatment: "beam"`, `beam_count: 3` and
  `joint_count: 4`

### Requirement: Beam tools fail clearly

The beam behaviour SHALL fail with a named `error_type` and add nothing in
each of these cases:
- a study that is not static, or a part with no bodies: `invalid_input`;
- `joints` or `beams` on a study with no beams: `invalid_input`, with a hint
  to call `set_study_beams`;
- `per_length` without `beams`: `invalid_input`;
- the Simulation add-in missing: `simulation_unavailable`, as for the other
  simulation tools.

#### Scenario: Joints before beams

- **WHEN** `add_fixture` is given `joints` on a solid study
- **THEN** it fails with `invalid_input` and a hint to call `set_study_beams`
  first

### Requirement: Every adapter layer exposes the beam methods

The base adapter, the circuit-breaker and connection-pool wrappers, the mock
adapter and the real adapter SHALL all expose `set_study_beams`,
`list_beam_joints` and `add_gravity`. They SHALL also all accept the
`joints`, `beams` and `per_length` arguments of `add_fixture` and
`add_load`. The base adapter's methods SHALL return an error saying the
method is not implemented. The mock SHALL apply the same validation and
errors as the real adapter, and give deterministic results.

#### Scenario: The mock runs the frame workflow

- **WHEN** a test drives the mock through `create_study`, `set_study_beams`,
  `add_fixture` on joints, `add_load` on beams with `per_length`,
  `add_gravity`, `run_study` and `get_study_results`
- **THEN** every call succeeds, and the results carry `beam_stress_mpa` and
  no `von_mises_mpa`
