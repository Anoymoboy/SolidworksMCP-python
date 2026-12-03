# tools/static-simulation Specification

## Purpose
Lets an agent set up, run and read SOLIDWORKS Simulation linear static
studies on the active part - material, fixtures, loads, mesh, solve and
results - with faces named by `list_faces` ids or points, in N, MPa and mm.

## Requirements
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

### Requirement: Simulation tools name the study they act on
Every simulation tool except `create_study` and `list_studies` SHALL take an
optional `study` name. Omitted, it SHALL mean the active study. A name that
matches no study, or no study at all, SHALL be an error naming the studies
that exist.

#### Scenario: Default to the active study
- **WHEN** `add_fixture` is called without `study` after `create_study`
  named `Static 1`
- **THEN** the fixture is added to `Static 1`

#### Scenario: Unknown study
- **WHEN** `run_study` is called with `study: "Nope"` on a part whose only
  study is `Static 1`
- **THEN** the response has `status: "error"` and its message lists
  `Static 1`

### Requirement: set_study_material applies and reads back a library material
The server SHALL register `set_study_material` taking a required
`material_name`, an optional `database` (the SOLIDWORKS Materials library
when omitted, as for `set_material`) and an optional `component` (an
assembly's component instance name). On a part it SHALL apply the material
to the study's solid bodies and to the part (as SOLIDWORKS' Apply Material
does). On an assembly it SHALL apply it to the named component's bodies, or
to every component when `component` is omitted. It SHALL return
`material`, `elastic_modulus_mpa`, `poisson_ratio` and
`yield_strength_mpa` as read from the library (`null` when the library does
not define one). An unknown material, and `component` on a part or naming a
component the assembly does not have, SHALL be an error.

#### Scenario: Cast carbon steel
- **WHEN** `set_study_material` is called with `material_name: "Cast Carbon
  Steel"`
- **THEN** the response has `status: "success"`, `data.material: "Cast
  Carbon Steel"` and a positive `data.elastic_modulus_mpa`

#### Scenario: Unknown material
- **WHEN** `set_study_material` is called with `material_name: "Unobtainium"`
- **THEN** the response has `status: "error"` and suggests
  `list_available_materials`

#### Scenario: One component of an assembly
- **WHEN** `set_study_material` is called on an assembly study with
  `material_name: "6061 Alloy"` and `component: "Alu-1"`
- **THEN** the response names `Alu-1` and only that component's bodies
  change material

### Requirement: Faces are named by face_id or by a point on them
`add_fixture` and `add_load` SHALL take `faces`: a non-empty list. On a
part, each item is a `face_id` from `list_faces` or a point `[x, y, z]` in
mm on the face. On an assembly, each item is `{"component": <instance
name>, "point_mm": [x, y, z]}` (see `tools/assembly-simulation`). Every
item SHALL resolve to exactly one face before anything is added; if any
item does not, the tool SHALL return an error naming that item and add
nothing. The response SHALL list the resolved faces (`face_id` or
`component`, `surface`, `area_mm2`).

#### Scenario: Two hole faces by id
- **WHEN** `add_fixture` is called with the two `face_id`s that `list_faces`
  grouped as internal cylinders
- **THEN** one fixture is added on both faces and `data.faces` lists two
  cylinders

#### Scenario: A point that is not on the part
- **WHEN** `add_load` is called with one valid `face_id` and the point
  `[500, 500, 500]`
- **THEN** the response has `status: "error"`, names the point, and the
  study has no new load

### Requirement: add_fixture adds a fixed or immovable fixture
The server SHALL register `add_fixture` taking `faces` and `fixture_type`,
which accepts `fixed` (the default) and `immovable`. A fixed fixture SHALL
restrain every degree of freedom of the faces (`swsRestraintTypeFixed`); an
immovable fixture SHALL restrain translations only
(`swsRestraintTypeImmovable`), leaving shell rotations free. The response
`data` SHALL contain the fixture's `name` (`Fixed-n` or `Immovable-n`),
`fixture_type` and `faces`.

#### Scenario: Fix an end face
- **WHEN** `add_fixture` is called with the end face of a bar
- **THEN** the response has `status: "success"` and `data.fixture_type:
  "fixed"`, and `list_studies` counts one fixture

#### Scenario: Immovable edges of a sheet-metal part
- **WHEN** `add_fixture` is called with `fixture_type: "immovable"` on the
  edge faces of a sheet-metal part
- **THEN** the restraint is added with restraint type 1, `data.name` is
  `Immovable-1`, and a solved study deflects more than with `fixed`

### Requirement: add_load adds a force
The server SHALL register `add_load` (`faces`, `load_type`, `value`,
`direction`, `reverse`). A `force` is `value` N in total over the faces;
`direction` is `normal` (default: into each face) or a reference plane's
name (along its normal); `reverse` flips it. `data` SHALL hold `name`,
`load_type`, `value`, `units`, `direction`, `reverse` and `faces`.

#### Scenario: Normal force on an annular face
- **WHEN** `add_load` is called with `load_type: "force"`, `value: 1000` and
  the ring-shaped end face of a tube
- **THEN** the response has `status: "success"`, `data.units: "N"` and
  `data.direction: "normal"`

#### Scenario: Force along a plane's normal
- **WHEN** `add_load` is called with `load_type: "force"`, `value: 100`,
  `direction: "Top Plane"` and `reverse: true` on a cantilever's free end
- **THEN** the force acts along -Y (Top Plane's normal is +Y)

### Requirement: add_load adds a pressure
With `load_type: "pressure"`, `add_load` SHALL apply a uniform pressure of
`value` MPa normal to each face, pushing into it unless `reverse` is true.
`direction` SHALL be `normal` for a pressure; anything else, and a `value`
that is not positive, SHALL be an error that adds nothing.

#### Scenario: Pressure equal to a force
- **WHEN** `add_load` is called with `load_type: "pressure"` and `value: 10`
  on the 100 mm2 end face of a bar
- **THEN** the response has `data.units: "MPa"`, and after `run_study` the
  bar's displacement matches the one under a 1000 N normal force

#### Scenario: Invalid load
- **WHEN** `add_load` is called with `load_type: "pressure"` and
  `direction: "Top Plane"`, or with `value: 0`
- **THEN** the response has `status: "error"` and nothing is added

### Requirement: mesh_study meshes the study
The server SHALL register `mesh_study` taking `quality` (`high`, the default,
or `draft`) and an optional `element_size_mm` (the SOLIDWORKS default size
when omitted). The response `data` SHALL contain `quality`,
`element_size_mm` (the size used), `node_count` and `element_count`. A mesh
that fails SHALL be an error.

#### Scenario: Default size, high quality
- **WHEN** `mesh_study` is called with no input on a 10 x 10 x 100 mm bar
- **THEN** the response has `status: "success"`, `data.quality: "high"`, a
  positive `data.element_size_mm` and positive node and element counts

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

### Requirement: list_studies describes every study
The server SHALL register a read-only `list_studies` tool. It SHALL return
`studies` (one entry per study: `name`, `study_type`, `active`, `material`,
`fixture_count`, `load_count`, `meshed`, `node_count`, `element_count`,
`has_results`) and `active_study`. A part with no studies SHALL return an
empty list, not an error. It SHALL NOT load the Simulation add-in; without
it the list is empty and `data.simulation_loaded` is false.

#### Scenario: After setup
- **WHEN** a study has a material, one fixture and one load, and is not yet
  meshed
- **THEN** its entry has `fixture_count: 1`, `load_count: 1`,
  `meshed: false` and `has_results: false`

### Requirement: Simulation needs a part and the add-in
Every simulation tool SHALL return `status: "error"` when no document is
active or the active document is a drawing. `set_study_beams` and
`create_solid_copy` SHALL also refuse an assembly; the other simulation
tools SHALL work on a part or an assembly. When the Simulation add-in
cannot be loaded or is not licensed, the tool SHALL return
`error_type: "simulation_unavailable"`.

#### Scenario: Drawing active
- **WHEN** `create_study` is called while a drawing is active
- **THEN** the response has `status: "error"` and says it needs a part or
  an assembly

#### Scenario: Assembly active
- **WHEN** `create_study` is called while an assembly is active
- **THEN** the study is created on the assembly

### Requirement: Every adapter layer exposes the simulation methods
The base adapter interface, circuit breaker, connection pool, mock adapter
and real adapter SHALL each expose `create_study`, `set_study_material`,
`add_fixture`, `add_load`, `mesh_study`, `run_study`, `get_study_results`
and `list_studies` with the payloads above. The mock adapter SHALL keep its
studies per part and return the same shapes, so tests run without
SOLIDWORKS.

#### Scenario: Mock workflow
- **WHEN** a mock part goes through create, material, fixture, load, mesh,
  run and results
- **THEN** every call succeeds with the documented fields and
  `list_studies` reflects each step
