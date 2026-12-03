# tools/assembly-simulation Specification

## Purpose
Lets an agent run SOLIDWORKS Simulation studies on an assembly: name faces
by component, give each component its material, say how touching
components interact (bonded, no penetration or free), join components with
bolt and pin connectors, and read the forces those connectors carry. Units
are N, N·m, MPa and mm.

## Requirements
### Requirement: Faces on an assembly are named by component and point

On an assembly, every `faces` item of `add_fixture`, `add_load`,
`add_remote_load`, `add_contact_set` and `add_pin_connector` SHALL be
`{"component": <instance name>, "point_mm": [x, y, z]}`, with the point in
that component's part coordinates (as `add_mate` takes it). Only that
component's faces are searched. The reply SHALL list each resolved face
with its `component`, `surface` and `area_mm2`.

An item without `component` on an assembly, or a point on no face of the
component, SHALL fail with `invalid_input` naming the item; a component the
assembly does not have SHALL fail with `not_found` listing the components,
as `add_mate` does. Nothing is added.

#### Scenario: A fixture on a component face

- **WHEN** an assembly holds `Plate-1` and `add_fixture` is given
  `[{"component": "Plate-1", "point_mm": [100, 25, 5]}]`
- **THEN** one fixture is added and the reply lists one face of `Plate-1`

#### Scenario: A point without a component

- **WHEN** `add_load` is given `[[0, 25, 5]]` on an assembly
- **THEN** the call fails with `invalid_input` and says to name the
  component

#### Scenario: An unknown component

- **WHEN** an item names `Nope-1`
- **THEN** the call fails with `not_found` and lists the assembly's
  components

### Requirement: Components have their own materials

`set_study_material` SHALL take an optional `component` (an instance name).
On an assembly it SHALL apply the material to that component's bodies in
the study, or to every component when `component` is omitted, and read the
library properties back as on a part.

#### Scenario: A steel and aluminium bar

- **WHEN** an assembly is two 10 x 10 x 50 mm bars end to end along X,
  `Steel-1` in Plain Carbon Steel and `Alu-1` set to 6061 Alloy, bonded,
  fixed at x = 0 with 1000 N axial on x = 100
- **THEN** the maximum displacement is within 2 % of
  F (L₁ / (E₁ A) + L₂ / (E₂ A)), with each E as `set_study_material` reads
  it back (0.00963 mm for 210 and 69 GPa), and the summed reaction is
  1000 N within 0.5 %

### Requirement: Touching components are bonded unless a contact set says otherwise

Components that touch SHALL be bonded, as SOLIDWORKS sets them.
`add_contact_set` SHALL add a contact of type `bonded`, `no_penetration` or
`free` between `faces_a` and `faces_b`, through the adapter method
`add_contact_set`. The two groups SHALL be on different components. The
reply SHALL give the contact set's name, its type as SOLIDWORKS reads it
back, and both face lists. `list_studies` SHALL report a study's
`contact_set_count` and `connector_count`.

There SHALL be no tool that changes the global contact: SOLIDWORKS 2025
reads a new global contact back but solves the components as bonded
(probe, two cases).

#### Scenario: Two plates in contact

- **WHEN** `add_contact_set` is given the touching faces of `PlateA-1` and
  `PlateB-1` with `contact_type: "no_penetration"`
- **THEN** the reply names a contact set of type `no_penetration`, and
  `list_studies` counts one contact set

#### Scenario: Both groups on one component

- **WHEN** `faces_a` and `faces_b` are on the same component
- **THEN** the call fails with `invalid_input` and adds nothing

### Requirement: Bolt connectors

`add_bolt_connector` SHALL add a bolt with a nut, through the adapter method
`add_bolt_connector`, between `head_edge` and `nut_edge`: each
`{"component": <instance name>, "point_mm": [x, y, z]}`, a point on the rim
of the hole where the head (or nut) sits, on different components. It SHALL
take `shank_diameter_mm` (required), `head_diameter_mm` (optional; SOLIDWORKS
derives one), `preload_n` (axial; default 1 N, negligible) and `material` (a
library material, Alloy Steel by default). The reply SHALL give the
connector's name and the values SOLIDWORKS read back.

It SHALL fail with `invalid_input` and add nothing when:
- `preload_n` is not positive (a zero preload stops the solve in a
  SOLIDWORKS dialog);
- the study has no contact set between the head and nut components (the
  solve would stop in another dialog);
- SOLIDWORKS refuses the bolt; the message names SOLIDWORKS' error.

#### Scenario: Prying in a lap joint

- **WHEN** plate B (100 x 50 x 10 mm, x 0-100) lies on plate A, which
  spans x 50-150, joined by one bolt at x = 75 with a no-penetration
  contact set between the plates; A is fixed at x = 150 and 1000 N pulls
  B's whole top face away from A
- **THEN** the bolt's axial force in `connector_forces` is within 1 % of the
  lever value 1000 N × 50 / 25 = 2000 N (B pivots on the overlap's edge at
  x = 100), and the summed reaction is 1000 N within 0.5 %

#### Scenario: A bolt without a contact set

- **WHEN** `add_bolt_connector` is called on two plates with no contact set
  between them
- **THEN** the call fails with `invalid_input` and says to add a
  `no_penetration` contact set first

### Requirement: Pin connectors

`add_pin_connector` SHALL add a pin, through the adapter method
`add_pin_connector`, between concentric cylindrical `faces_a` and
`faces_b` on two components, with `keyed` (no rotation about the pin;
default false). Faces that are not concentric cylinders SHALL fail with
`invalid_input`.

#### Scenario: A keyed pin carries a shear load

- **WHEN** two 10 mm thick plates are joined by a keyed pin through coaxial
  10 mm holes, with a free contact set between the plates; one plate is
  fixed and the other takes 1000 N in its plane
- **THEN** the pin's shear force in `connector_forces` is within 1 % of
  1000 N, and its bending moment within 1 % of 1000 N × 10 mm = 10 N·m
  (the distance between the plates' mid-planes)

### Requirement: Connector forces in the results

On a solved assembly study with connectors, `get_study_results` SHALL add
`connector_forces`: one entry per connector with `name`, `type` (`bolt` or
`pin`), `shear_n`, `axial_n` (tension positive), `bending_n_m` and
`torque_n_m`. A study without connectors SHALL leave it out.

#### Scenario: No connectors

- **WHEN** the bonded steel and aluminium bar is solved
- **THEN** its results have no `connector_forces`

### Requirement: Frequency and buckling on assemblies

Frequency and buckling studies SHALL work on assemblies with bonded
components. A contact set other than `bonded` on a frequency or buckling
study SHALL fail with `invalid_input`: SOLIDWORKS solves it as bonded
(probe: the same frequency with and without a no-penetration set).

#### Scenario: A bonded cantilever's frequency

- **WHEN** two 20 x 20 x 200 mm steel bars, bonded end to end, are fixed at
  x = 0 and solved in a frequency study
- **THEN** the first frequency is within 3 % of the one-piece 400 mm bar's
  104.8 Hz

### Requirement: Assembly tools fail clearly

`add_contact_set`, `add_bolt_connector` and `add_pin_connector` SHALL fail
with `invalid_input` on a part ("contacts and connectors join components of
an assembly"). `set_study_beams` and `create_solid_copy` SHALL fail with
`wrong_document_type` on an assembly, as for any other wrong document. The Simulation add-in missing SHALL give
`simulation_unavailable`.

#### Scenario: A contact set on a part

- **WHEN** `add_contact_set` is called on a part study
- **THEN** the call fails with `invalid_input`

### Requirement: Every adapter layer exposes the assembly methods

The base adapter, the circuit-breaker and connection-pool wrappers, the mock
adapter and the real adapter SHALL expose `add_contact_set`,
`add_bolt_connector` and `add_pin_connector`, and the `component`
parameters of `set_study_material` and `list_faces`. The base adapter's
methods SHALL return a not-implemented error. The mock SHALL apply the same
validation and give deterministic results.

#### Scenario: The mock runs the bolted joint

- **WHEN** a test drives the mock through a study on a two-component
  assembly, `add_contact_set`, `add_bolt_connector`, a fixture, a load,
  `run_study` and `get_study_results`
- **THEN** every call succeeds, and the results carry `connector_forces`
  with the bolt
