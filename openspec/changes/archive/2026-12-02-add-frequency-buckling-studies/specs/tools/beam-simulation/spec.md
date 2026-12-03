# Spec Delta

## MODIFIED Requirements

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
