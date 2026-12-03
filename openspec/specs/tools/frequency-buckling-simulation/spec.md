# tools/frequency-buckling-simulation Specification

## Purpose
Lets an agent find a part's natural frequencies and its buckling load
factors with SOLIDWORKS Simulation frequency and buckling studies. The
part's bodies can be solids, beams or a mix, set up with the same tools as
a static study. Units are Hz, rad/s, s, N and mm.

## Requirements
### Requirement: Frequency and buckling studies are created with a mode count

`create_study` SHALL accept `study_type: "frequency"` and
`study_type: "buckling"`, through the adapter method `create_study`. It
SHALL take an optional `modes`, an integer from 1 to 50: the number of
modes to find. Omitted, it SHALL be 5 for a frequency study and 1 for a
buckling study.

The reply SHALL give `study_type` and `modes` as read back from the study.
`modes` on a static study, or `adaptive` other than `none` on a frequency or
buckling study, SHALL fail with `invalid_input` and create nothing.

#### Scenario: A frequency study

- **WHEN** `create_study` is called with `name: "Modes"`,
  `study_type: "frequency"` and `modes: 6`
- **THEN** the reply has `study_type: "frequency"` and `modes: 6`, and
  `list_studies` shows `Modes` as the active study with `modes: 6`

#### Scenario: A buckling study with the default mode count

- **WHEN** `create_study` is called with `study_type: "buckling"` and no
  `modes`
- **THEN** the reply has `study_type: "buckling"` and `modes: 1`

#### Scenario: Modes on a static study

- **WHEN** `create_study` is called with `study_type: "static"` and
  `modes: 3`
- **THEN** the call fails with `invalid_input` and no study is created

### Requirement: The setup tools work on the new study types

`set_study_material`, `add_fixture`, `add_load`, `add_remote_load`,
`add_gravity`, `mesh_study` and `set_study_beams` SHALL work on frequency
and buckling studies as they do on static ones. `set_study_material` SHALL
keep the study's type and mode count.

A load on a frequency study is optional and pre-stresses it: compression
lowers the natural frequencies and tension raises them. The reply of a load
tool on a frequency study SHALL say so.

#### Scenario: Material on a frequency study

- **WHEN** `set_study_material` is called on a new, empty frequency study
  with `modes: 4`
- **THEN** `list_studies` still shows it as a frequency study with
  `modes: 4`

#### Scenario: A load on a buckling study

- **WHEN** `add_load` is called with a 1000 N force on a buckling study
- **THEN** the load is added as on a static study

#### Scenario: A pre-stressed frequency study

- **WHEN** the cantilever bar of "Frequency results" also takes a 1000 N
  compressive normal force on its free end
- **THEN** the reply of `add_load` says the load pre-stresses the
  frequency study
- **AND** after `run_study` its first frequency is within 1 % of
  f₁ √(1 − P / P꜀ᵣ) = 103.6 Hz, with P꜀ᵣ from "Euler column"

### Requirement: Frequency results

On a solved frequency study, `get_study_results` SHALL report:
- `modes`: one entry per mode found, in order, each with `mode` (from 1),
  `frequency_hz`, `angular_rad_s`, `period_s` and `mass_participation`
  (fractions in `x`, `y` and `z`);
- `cumulative_mass_participation` in `x`, `y` and `z` over the modes found;
- the mesh, as for a static study.

It SHALL NOT report displacements, stresses, the factor of safety or
reactions. The message SHALL give the first natural frequency in Hz.

#### Scenario: Cantilever bar

- **WHEN** a 20 x 20 x 400 mm Plain Carbon Steel bar, fixed on one end
  face, is solved in a frequency study with 4 modes
- **THEN** modes 1 and 2 (bending in the two directions of the square
  section) are each within 3 % of 104.8 Hz, from
  f₁ = (1.875² / 2π) √(E I / (ρ A L⁴))
- **AND** `period_s` of each mode is 1 / `frequency_hz` and `angular_rad_s`
  is 2π × `frequency_hz`

### Requirement: Buckling results

On a solved buckling study, `get_study_results` SHALL report:
- `modes`: one entry per mode found, in order, each with `mode` (from 1)
  and `load_factor`;
- `critical_load_factor`: the lowest positive load factor, or `null` when
  no factor is positive;
- the mesh, as for a static study.

It SHALL NOT report displacements, stresses, the factor of safety or
reactions. The message SHALL say that the buckling load is the applied
loads times `critical_load_factor`. A negative factor SHALL be reported as
it is, and the message SHALL say it means buckling under the reversed
loads.

#### Scenario: Euler column

- **WHEN** the 20 x 20 x 400 mm bar, fixed on one end face, takes a 1000 N
  compressive normal force on the other and is solved in a buckling study
- **THEN** `critical_load_factor` is within 3 % of 43.18, from
  P꜀ᵣ = π² E I / (4 L²) = 43 180 N

#### Scenario: Only negative factors

- **WHEN** the same bar takes 1000 N in tension instead
- **THEN** no factor is positive, `critical_load_factor` is `null`, and the
  message says the part would buckle only under the reversed loads

### Requirement: Beams in frequency and buckling studies

A frequency or buckling study whose bodies are beams, or beams and solid
blocks, SHALL solve and report the results above, with the frame supported
and point-loaded through solid blocks as in a static study.

#### Scenario: Beam column

- **WHEN** a 1500 mm 1.5 sch 40 pipe column stands on a fixed solid plate
  and takes 1000 N down on a small solid block on its top, in a buckling
  study with the pipe as a beam
- **THEN** `critical_load_factor` is within 5 % of 29.7, from
  P꜀ᵣ = π² E I / (4 L²) = 29 700 N (the plate's give lowers it a little)

#### Scenario: Beam cantilever frequency

- **WHEN** the same pipe, fixed through its base plate and with no tip
  block, is solved in a frequency study
- **THEN** its first frequency is within 5 % of 20.4 Hz

### Requirement: The mock runs frequency and buckling studies

The mock adapter SHALL create both study types, apply the same validation
and errors as the real adapter, and return deterministic results in the
shapes above.

#### Scenario: Mock workflows

- **WHEN** a test drives the mock through a frequency study (material,
  fixture, run, results) and a buckling study (material, fixture, load,
  run, results)
- **THEN** every call succeeds; the frequency results carry `modes` with
  increasing `frequency_hz`, and the buckling results carry a positive
  `critical_load_factor`
