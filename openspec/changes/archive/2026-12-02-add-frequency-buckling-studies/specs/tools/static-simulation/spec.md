# Spec Delta

## MODIFIED Requirements

### Requirement: create_study creates a static study and makes it active
The server SHALL register a `create_study` tool taking a required, non-blank
`name` and a `study_type` that accepts `static` (the default), `frequency`
and `buckling`, plus an optional `modes` for frequency and buckling studies
(see `tools/frequency-buckling-simulation`). It SHALL load the Simulation
add-in when it is not loaded, create a linear study of that type with a
solid mesh on the active part, and make it the active study. The response
`data` SHALL contain `name`, `study_type` and `material` (the solid body's
material name, or `null` when it has none), and `modes` for a frequency or
buckling study.

#### Scenario: First study on a part
- **WHEN** `create_study` is called with `name: "Static 1"` on a part made
  of AISI 1020 and the Simulation add-in is not loaded
- **THEN** the add-in is loaded, the response has `status: "success"`,
  `data.study_type: "static"` and `data.material: "AISI 1020"`, and
  `list_studies` shows `Static 1` as the active study

#### Scenario: Duplicate name
- **WHEN** `create_study` is called with the name of an existing study
- **THEN** the response has `status: "error"` and names the existing study

#### Scenario: Unsupported type
- **WHEN** `create_study` is called with `study_type: "thermal"`
- **THEN** the response has `error_type: "invalid_input"`, lists `static`,
  `frequency` and `buckling`, and no study is created

### Requirement: run_study solves the study
The server SHALL register `run_study`. It SHALL refuse to run (error, naming
what is missing) a study with no fixture or no material, and a static or
buckling study with no load; a frequency study needs no load. A study with
no mesh SHALL be meshed first with the defaults, and the response SHALL
say so (`data.meshed_with_defaults: true`). A solver failure SHALL be an
error carrying the SOLIDWORKS error code. On success `data` SHALL contain
`study`, `solve_seconds` and `meshed_with_defaults`.

#### Scenario: Run an unmeshed study
- **WHEN** `run_study` is called on a study with a material, a fixture and a
  load but no mesh
- **THEN** the study is meshed with the defaults, solved, and the response
  has `status: "success"` and `data.meshed_with_defaults: true`

#### Scenario: Missing fixture
- **WHEN** `run_study` is called on a study with no fixture
- **THEN** the response has `status: "error"` and says a fixture is needed

#### Scenario: A frequency study without loads
- **WHEN** `run_study` is called on a frequency study with a material and a
  fixture and no load
- **THEN** the study is solved and the response has `status: "success"`

#### Scenario: A buckling study without loads
- **WHEN** `run_study` is called on a buckling study with no load
- **THEN** the response has `status: "error"` and says a load is needed

### Requirement: get_study_results reports the key results
The server SHALL register `get_study_results`. For a solved static study,
`data` SHALL contain `displacement_mm` with `max_resultant` and the min/max
of `ux`, `uy` and `uz` (each with the `node` where it occurs),
`von_mises_mpa` with `min` and `max` (each with its `node`), and
`factor_of_safety` with `min` (`null` when the material has no yield
strength). For a solved frequency or buckling study, `data` SHALL contain
the mode results of `tools/frequency-buckling-simulation` instead. Every
result SHALL carry `study_type`. A study without results SHALL be an error
telling the agent to run it.

#### Scenario: Axial bar
- **WHEN** a 10 x 10 x 100 mm Plain Carbon Steel bar, fixed at one end with
  a 1000 N normal force on the other, has been run
- **THEN** `data.displacement_mm.max_resultant.value` is within 2 % of
  F L / (E A) = 0.00476 mm

#### Scenario: Not run yet
- **WHEN** `get_study_results` is called before `run_study`
- **THEN** the response has `status: "error"` and tells the agent to call
  `run_study`
