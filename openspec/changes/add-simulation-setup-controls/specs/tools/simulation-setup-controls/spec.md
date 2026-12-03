# Spec Delta

## Purpose
Lets an agent set up and read SOLIDWORKS Simulation studies beyond fixed
faces, forces and one global result: symmetry fixtures, torque and bearing
loads, a finer mesh where stress concentrates, changing a setup without a
new study, and results at chosen points or per assembly component. Units
are N, N·m, MPa and mm.

## ADDED Requirements

### Requirement: add_fixture accepts a symmetry fixture
`add_fixture` SHALL accept `fixture_type: "symmetry"` (restraint type 2,
`swsRestraintTypeSymmetric`) on planar faces only: it SHALL return an error
naming any non-planar face and add nothing. It works on static, frequency
and buckling studies, on parts and assemblies, like the other fixture types.
The response `name` SHALL be the restraint's name as SOLIDWORKS reads it
back.

#### Scenario: A half model matches the whole
- **WHEN** a 20 x 20 x 200 mm steel cantilever is cut lengthwise in half
  (10 x 20 x 200), its cut face given `fixture_type: "symmetry"`, its end
  fixed and half the tip load applied
- **THEN** its maximum displacement is within 2 % of the whole bar's under
  the full load

#### Scenario: A curved face
- **WHEN** `add_fixture` is called with `fixture_type: "symmetry"` on a
  cylindrical face
- **THEN** the response has `status: "error"`, says a symmetry fixture
  needs planar faces, and no fixture is added

### Requirement: add_load accepts a torque
`add_load` SHALL accept `load_type: "torque"`: `value` is the torque in N·m
(positive), applied about the common axis of the given cylindrical faces,
or about the reference axis named by `axis` when it is given. `reverse`
flips its sense (right-hand rule about the axis otherwise). It SHALL return
an error when a face is not cylindrical and no `axis` is given, when the
faces' axes differ, or when `axis` names no reference axis. `direction` and
`per_length` SHALL be refused with a torque. The response SHALL carry
`units: "N·m"`, the axis used (`axis_point_mm`, `axis_direction`) and the
faces.

#### Scenario: A twisted shaft
- **WHEN** a 20 mm diameter, 200 mm long steel shaft is fixed at one end
  face and `add_load` applies `load_type: "torque"`, `value: 100` on its
  outer cylindrical face within 20 mm of the other end
- **THEN** after `run_study` the von Mises stress probed on the surface at
  mid-length is within 5 % of sqrt(3) x 16 T / (pi d^3) = 110.3 MPa

#### Scenario: Torque on a flat face without an axis
- **WHEN** `add_load` is called with `load_type: "torque"` on a planar face
  and no `axis`
- **THEN** the response has `status: "error"` and says to give cylindrical
  faces or `axis`

### Requirement: add_bearing_load loads a hole or shaft
The server SHALL register `add_bearing_load` taking `faces` (cylindrical,
coaxial), `value` (N, positive, the total force), `direction` (a reference
plane's name, along its normal, or an `[x, y, z]` vector in the global
axes) perpendicular to the faces' axis, `reverse` and `distribution`
(`sinusoidal`, the default, or `parabolic`). It SHALL apply the force as
SOLIDWORKS' bearing load, on the side of the faces the force points to. The
response SHALL carry the read-back `name`, `value`, `distribution`, the
direction used and the faces. A non-cylindrical face, faces with different
axes, or a direction along the axis SHALL be an error, with nothing added.

#### Scenario: A pin-loaded lug
- **WHEN** a lug is fixed at its base and `add_bearing_load` applies 2000 N
  in its hole along the lug's length, away from the base
- **THEN** after `run_study` the summed reaction is 2000 N within 0.5 %,
  opposite the load

#### Scenario: A direction along the axis
- **WHEN** `add_bearing_load` is given a direction parallel to the hole's
  axis
- **THEN** the response has `status: "error"` and nothing is added

### Requirement: list_study_setup lists a study's items
The server SHALL register a read-only `list_study_setup` tool taking an
optional `study`. It SHALL return `study` and `items`: one entry per
fixture, load, contact set, connector and mesh control, each with `name`
(as SOLIDWORKS holds it), `kind` (`fixture`, `load`, `contact_set`,
`connector` or `mesh_control`), `type` (for example `fixed`, `symmetry`,
`force`, `pressure`, `torque`, `bearing`, `remote`, `gravity`, `bolt`,
`pin`, `no_penetration`), `entity_count` and `suppressed`, plus the counts
per kind. A study with nothing set up SHALL return an empty list.

#### Scenario: After setup
- **WHEN** a study has a fixed fixture, a force and a mesh control
- **THEN** `items` lists three entries with kinds `fixture`, `load` and
  `mesh_control`, and the names match the add tools' replies

### Requirement: remove_study_item deletes an item by name
The server SHALL register `remove_study_item` taking `name` and an optional
`study`. It SHALL delete the fixture, load, contact set, connector or mesh
control with that name, then read the setup back and return `removed`
(`name`, `kind`, `type`) and the remaining counts per kind. If the study
had results, the response SHALL say they are stale and `run_study` must be
called again. An unknown name SHALL be an error listing the study's item
names; nothing is removed.

#### Scenario: Replace a load
- **WHEN** a bar has a fixed end and two 1000 N axial loads, one is removed
  with `remove_study_item`, and the study is run
- **THEN** the summed reaction is 1000 N within 0.5 %

#### Scenario: Unknown name
- **WHEN** `remove_study_item` is called with `name: "Force-9"` on a study
  with `Fixed-1` and `Force-1`
- **THEN** the response has `status: "error"` and lists `Fixed-1` and
  `Force-1`

### Requirement: add_mesh_control refines the mesh locally
The server SHALL register `add_mesh_control` taking `faces` (faces, as for
`add_fixture`), or `edges` (`[x, y, z]` points on edges, or
`{component, point_mm}` on an assembly), an `element_size_mm` (positive,
below the study's global element size), an optional `ratio` (growth from
the control outwards, 1.1 to 3, default 1.5) and `study`. It SHALL read
back the control's `name`, `element_size_mm`, `ratio` and entity count. The
next `mesh_study` or `run_study` SHALL apply it; `mesh_study` SHALL report
the controls it applied. An element size not below the global size SHALL
be an error.

#### Scenario: A finer mesh at a hole
- **WHEN** a 100 x 40 x 5 mm steel plate with an 8 mm centre hole is pulled
  at 1000 N along its length, meshed at the default size, then given a 0.5
  mm control on the hole face and meshed again
- **THEN** the second mesh has more elements, and the peak von Mises stress
  at the hole is within 5 % of Kt x the net-section stress (Kt from
  Peterson's chart for d/W = 0.2, about 2.51)

#### Scenario: Element size too large
- **WHEN** `add_mesh_control` is called with an `element_size_mm` larger
  than the study's default element size
- **THEN** the response has `status: "error"` and gives the default size

### Requirement: probe_study_results reads results at points
The server SHALL register a read-only `probe_study_results` taking `points`
(1 to 50; `[x, y, z]` mm on a part, `{component, point_mm}` on an
assembly, each on or within 1 mm of the model) and `study`. For a solved
static study it SHALL return, for each point, the nearest mesh node
(`node`, `node_mm`, `distance_mm`), the displacement (`ux`, `uy`, `uz`,
`resultant`, mm) and `von_mises_mpa` there. A point farther than 1 mm from
every node of the model SHALL be an error naming it. A frequency or
buckling study, or one without results, SHALL be an error.

#### Scenario: An axial bar along its length
- **WHEN** a 10 x 10 x 100 mm steel bar, fixed at x = 0 with 1000 N along
  +x on x = 100, is probed at x = 50 and x = 100 on its axis
- **THEN** `ux` is within 3 % of F x / (E A) at both points, and
  `von_mises_mpa` at x = 50 is within 3 % of F / A = 10 MPa

#### Scenario: A point off the model
- **WHEN** `probe_study_results` is given `[500, 500, 500]`
- **THEN** the response has `status: "error"` and names the point

### Requirement: Stress and displacement per assembly component
On a solved static study of an assembly, `get_study_results` SHALL add
`component_stress`: one entry per component with `component`,
`von_mises_max_mpa` (with its `node`) and `displacement_max_mm`. The
largest `von_mises_max_mpa` SHALL equal the model's `von_mises_mpa.max`.

#### Scenario: Steel and aluminium bars in series
- **WHEN** a steel bar and an aluminium bar of the same 10 x 10 mm section,
  bonded end to end, are fixed at one end and pulled 1000 N at the other
- **THEN** `component_stress` has two entries, each with a von Mises stress
  near F / A = 10 MPa away from the ends, and the aluminium bar's
  `displacement_max_mm` is the larger

### Requirement: Every adapter layer exposes the setup-control methods
The base adapter interface, circuit breaker, connection pool, mock adapter
and real adapter SHALL each expose `add_bearing_load`,
`list_study_setup`, `remove_study_item`, `add_mesh_control` and
`probe_study_results`, and accept the new `add_fixture` and `add_load`
values. The mock adapter SHALL return the same shapes and errors (a
torque's and a bearing load's reactions in the mock's simple estimate, the
probe as the mock's axial estimate), so tests run without SolidWorks.

#### Scenario: Mock remove
- **WHEN** the mock adapter has a study with two loads and
  `remove_study_item` removes one
- **THEN** `list_study_setup` lists one load and `list_studies` counts one
