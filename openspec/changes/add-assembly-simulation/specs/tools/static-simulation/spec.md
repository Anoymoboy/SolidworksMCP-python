# Spec Delta

## MODIFIED Requirements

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
