# tools/beam-simulation Specification

## Purpose
Lets an agent analyse a frame (such as a weldment built by the weldment
tools) in a linear static study. Its members are treated as beams or
trusses. It is supported and point-loaded through solid bodies it touches.
Distributed loads go along beams, gravity acts on the whole frame, and the
results are beam stresses. Units are N, N/m, MPa and mm throughout.

## Requirements
### Requirement: set_study_beams sets how bodies are treated

`set_study_beams` SHALL set how bodies of a static, frequency or buckling
study are treated, through the adapter method `set_study_beams`:
- `bodies` is `"all"` (the default), or a list of body names or mm points
  on a body;
- `element` is `beam` (the default), `truss` or `solid`;
- `torsional_constant_mm4`, `shear_factor_y` and `shear_factor_z` are
  optional section values for beams and trusses.

The reply SHALL list every body of the study with its treatment (`beam`,
`truss` or `solid`). For beams and trusses, it SHALL also give the section
values SOLIDWORKS reports.

Calling it on bodies that are already beams SHALL change their element type
or section values without converting them again. The adapter SHALL NOT
select any simulation element.

#### Scenario: A frame becomes beams

- **WHEN** an agent creates a static study on a part with three structural
  members and calls `set_study_beams` with no arguments
- **THEN** the reply lists three bodies treated as `beam`

#### Scenario: A cable is a truss

- **WHEN** the agent then calls `set_study_beams` with the cable body's
  name, `element: "truss"`
- **THEN** that body reads back as `truss` and the other two stay `beam`

#### Scenario: A support block stays solid

- **WHEN** the part also has a base plate extruded as its own body
- **THEN** `set_study_beams` with no arguments leaves the plate `solid` and
  converts only the structural members

#### Scenario: Section values

- **WHEN** an agent sets `torsional_constant_mm4: 27800` and shear factors
  of 1 on a beam
- **THEN** the reply reads back 27800 mm⁴ and 1.0 for that beam

#### Scenario: A body that is not in the part

- **WHEN** `bodies` names a body the part does not have, or a point that is
  on no body
- **THEN** the call fails with `invalid_input` naming it, and no body is
  changed

#### Scenario: Beams in a buckling study

- **WHEN** an agent creates a buckling study on a part with one structural
  member and two solid blocks and calls `set_study_beams` with no arguments
- **THEN** the reply lists the member as `beam` and the blocks as `solid`

### Requirement: Frames are supported through solid bodies

On a study with beams, `add_fixture` and `add_load` on `faces` SHALL act on
faces of solid bodies, as they do today. A beam whose end touches a solid
body's face SHALL be connected to that body, so that a fixture or load on
the solid reaches the frame.

`add_fixture` or `add_load` on `faces` of a body treated as a beam SHALL
fail with `invalid_input`. The message SHALL say that beams are supported
through a solid body they touch and loaded through `beams`.

#### Scenario: A cantilever fixed through an end plate

- **WHEN** a 1500 mm straight member stands on a solid plate at x = 0, the
  plate's far face is fixed, and a small solid block at x = 1500 takes 1000
  N downward on its face
- **THEN** the summed reaction is 1000 N within 0.5 %
- **AND** the tip deflection is within 5 % of P·L³ / (3·E·I) for the
  member's section and material

#### Scenario: A face on a beam

- **WHEN** `add_fixture` gives `faces` on a body that is a beam
- **THEN** the call fails with `invalid_input` and says to support beams
  through a solid body they touch

### Requirement: Forces along beams

`add_load` SHALL accept `beams` (beam names or mm points on them) in place
of `faces`, for a force along a reference plane's normal:
- `per_length: false` (the default): `value` is the total force in N on
  each beam;
- `per_length: true`: `value` is in N/m, and each beam carries `value` ×
  its length.

The summed reaction of a solved study SHALL equal the loads applied,
whichever way SOLIDWORKS stores a per-length force. The reply SHALL give the
total force applied to each beam in N as `applied_total_n`.

#### Scenario: A uniform load on a cantilever

- **WHEN** the plate-supported 1500 mm cantilever takes 2000 N/m downward
  with `per_length: true`
- **THEN** the reply says 3000 N was applied, the summed vertical reaction
  is 3000 N within 0.5 %, and the tip deflection is within 5 % of
  w·L⁴ / (8·E·I)

#### Scenario: A total force on a beam

- **WHEN** 3400 N is applied to a beam with `per_length: false`
- **THEN** the summed reaction rises by 3400 N within 0.5 %

### Requirement: add_gravity adds gravity

`add_gravity` SHALL add gravity to a study:
- `direction` is a reference plane's name (default Top Plane); gravity
  pulls against its normal, down for Top Plane;
- `reverse` makes it pull along the normal;
- `acceleration_m_s2` is the size (default 9.81).

The reply SHALL read back the acceleration vector SOLIDWORKS stored, in
m/s². A study SHALL hold at most one gravity load; a second call SHALL
replace the first and say so. Gravity SHALL work on solid, beam and mixed
studies alike.

#### Scenario: Gravity on a frame

- **WHEN** gravity of 9.81 m/s² acts downward on a supported frame of total
  mass m (members and blocks) with no other load
- **THEN** the summed reaction is m × 9.81 N within 0.5 %

### Requirement: Beam results

On a solved study with beams, `get_study_results` SHALL report:
- the displacement range, as today;
- the summed reactions;
- `beam_stress_mpa`: axial (the normal stress along the beam's axis at the
  fibre SOLIDWORKS reports, so it includes bending), bending in direction 1,
  bending in direction 2, and worst case, each with its minimum and maximum
  and the element where each occurs.

For a study whose bodies are all beams or trusses, it SHALL leave
`von_mises_mpa` and the factor of safety out, and say in the message that
the stresses are beam stresses. A mixed study SHALL report both sets, with
`von_mises_mpa` labelled as the solid bodies' stress.

#### Scenario: Bending stress of a cantilever

- **WHEN** the plate-supported cantilever with 1000 N at its tip is solved
- **THEN** the maximum worst-case beam stress is within 3 % of M·c / I, with
  M = 1000 N × 1500 mm and c the section's extreme fibre distance

#### Scenario: An axial member

- **WHEN** the plate-supported cantilever takes 1000 N along its axis on the
  tip block
- **THEN** the beam's axial stress is within 1 % of P / A, with A the
  profile's area

#### Scenario: A solid study is unchanged

- **WHEN** a study without beams is read
- **THEN** the payload is the same as before this change, with no
  `beam_stress_mpa`

### Requirement: Listing shows beams

`list_studies` SHALL report each study's `body_treatment` as `solid`,
`shell`, `beam` or `mixed`, with `beam_count` when the study has beams.

#### Scenario: A beam study is listed

- **WHEN** a study holds three beams and one solid plate
- **THEN** its entry has `body_treatment: "mixed"` and `beam_count: 3`

### Requirement: Beam tools fail clearly

The beam behaviour SHALL fail with a named `error_type` and add nothing in
each of these cases:
- a study that is not static, frequency or buckling, or a part with no
  bodies: `invalid_input`;
- `beams` on a study with no beams: `invalid_input`, with a hint to call
  `set_study_beams`;
- `per_length` without `beams`: `invalid_input`;
- both `faces` and `beams`: `invalid_input`;
- the Simulation add-in missing: `simulation_unavailable`, as for the other
  simulation tools.

#### Scenario: Beams before set_study_beams

- **WHEN** `add_load` is given `beams` on a study whose bodies are all solid
- **THEN** it fails with `invalid_input` and a hint to call
  `set_study_beams` first

### Requirement: Every adapter layer exposes the beam methods

The base adapter, the circuit-breaker and connection-pool wrappers, the mock
adapter and the real adapter SHALL all expose `set_study_beams` and
`add_gravity`. They SHALL also all accept the `beams` and `per_length`
arguments of `add_load`. The base adapter's methods SHALL return an error
saying the method is not implemented. The mock SHALL apply the same
validation and errors as the real adapter, and give deterministic results.

#### Scenario: The mock runs the frame workflow

- **WHEN** a test drives the mock through `create_study`, `set_study_beams`,
  `add_fixture` on a plate face, `add_load` on beams with `per_length`,
  `add_gravity`, `run_study` and `get_study_results`
- **THEN** every call succeeds, and the results carry `beam_stress_mpa`
