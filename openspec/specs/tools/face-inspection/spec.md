# tools/face-inspection Specification

## Purpose
Lets an agent read the faces of the active part and their geometry, so it can
identify a face from a description ("the two bolt holes", "the annular end
face") before acting on it, and refer to that face again by a stable id.

## Requirements
### Requirement: list_faces is exposed as a read-only MCP tool
The server SHALL register a read-only `list_faces` tool. With no input it
SHALL describe every face of every solid body of the active part. On an
active assembly it SHALL take `component` (an instance name) and describe
that component's faces, with every position (`box_mm`,
`point_on_face_mm`, axis points) in the component's part coordinates and
each entry carrying `component`. It SHALL NOT change the model or the
current selection.

On success the response SHALL contain `status: "success"`, `message`,
`execution_time` and `data` with `faces`, `groups`, `face_count`,
`returned` and `truncated`.

#### Scenario: List the faces of a block
- **WHEN** `list_faces` is called with no input on a part that is one
  100 x 50 x 10 mm block
- **THEN** the response has `status: "success"`, `data.face_count` is 6,
  `data.returned` is 6, `data.truncated` is false, and every face has
  `surface: "plane"`

#### Scenario: The selection is left alone
- **WHEN** an edge is selected and `list_faces` is called
- **THEN** the same edge is still the only selection afterwards

#### Scenario: One component of an assembly
- **WHEN** an assembly holds `Plate-1`, a 100 x 50 x 10 mm block with one
  10 mm hole, placed away from the origin, and `list_faces` is called with
  `component: "Plate-1"`
- **THEN** it lists 7 faces of `Plate-1`, one an internal cylinder of
  radius 5 mm, with points in the block's own coordinates

### Requirement: Every face is described in millimetres
Each entry of `data.faces` SHALL contain `index` (position in this result),
`face_id`, `body_index`, `surface` (one of `plane`, `cylinder`, `cone`,
`sphere`, `torus`, `other`), `area_mm2`, `box_mm` (`min` and `max` as
`[x, y, z]`), `point_on_face_mm`, `point_source`, `loop_count`, `edge_count` and
`adjacent_faces` (the `index` values of faces sharing an edge with it).
Lengths SHALL be in mm, areas in mm2, directions as unit vectors.

#### Scenario: Annular face
- **WHEN** a 10 mm thick plate has one through hole and `list_faces` is
  called
- **THEN** the two large planar faces each have `loop_count: 2`, and the
  hole's cylindrical face lists both of them in `adjacent_faces`

### Requirement: The reported point lies inside its face
`point_on_face_mm` SHALL be a point that lies on the face, away from its
edges, so that passing it as the `point` of `select_face_edges` resolves the
same face. For a face with a hole in its middle the point SHALL NOT be the
centre of the hole. Each face SHALL report `point_source`: `tessellation`
when this holds, or `box_center` when the face could not be tessellated and
the point is its projected box centre, which may lie on an edge.

#### Scenario: Point round-trips through select_face_edges
- **WHEN** `select_face_edges` is called with `point` set to any face's
  `point_on_face_mm` from `list_faces`
- **THEN** it selects the edges of that same face (its reported face centre
  matches the listed face)

#### Scenario: Annular face point is on material
- **WHEN** the listed face is a ring-shaped planar face
- **THEN** its `point_source` is `tessellation` and its `point_on_face_mm`
  lies between the inner and outer boundaries, not at the centre of the ring

### Requirement: Surface parameters are reported per surface type
Each face SHALL carry the parameters of its surface type: `normal` (outward)
for a plane; `axis_point_mm`, `axis` and `radius_mm` for a cylinder;
`axis_point_mm`, `axis`, `radius_mm` (the radius at `axis_point_mm`) and
`half_angle_deg` for a cone; `center_mm` and
`radius_mm` for a sphere; `center_mm`, `axis`, `major_radius_mm` and
`minor_radius_mm` for a torus. A value the adapter cannot read SHALL be
`null`, never guessed.

#### Scenario: Cylinder parameters
- **WHEN** a part has a 8 mm diameter hole whose axis is parallel to Y
- **THEN** that face has `surface: "cylinder"`, `radius_mm` of about 4 and
  an `axis` of `[0, 1, 0]` or `[0, -1, 0]`

#### Scenario: Cone parameters
- **WHEN** a part has a countersink (a conical face) and `list_faces` is
  called
- **THEN** that face has `surface: "cone"`, an `axis_point_mm` on the
  countersink's axis, `radius_mm` at that point and a `half_angle_deg`
  equal to half the countersink angle

#### Scenario: Plane normal points out of the material
- **WHEN** a block's top face (highest Y) is listed
- **THEN** its `normal` is `[0, 1, 0]`

### Requirement: Cylinders say whether they are holes or bosses
Each cylindrical face SHALL carry `convexity`: `internal` when the material
surrounds it (a hole or bore, the outward normal points towards the axis) or
`external` when it surrounds material (a shaft or boss).

#### Scenario: Hole and shaft
- **WHEN** a part has a through hole and a cylindrical boss and
  `list_faces` is called
- **THEN** the hole's face has `convexity: "internal"` and the boss's
  side face has `convexity: "external"`

### Requirement: Similar faces are grouped
`data.groups` SHALL collect faces with the same surface type and size:
cylinders with the same radius, convexity and axis direction; planes with
the same normal and area. Each group SHALL give a short `description`, a
`count` and the member `faces` indices. Faces with no match are not grouped.

#### Scenario: Two equal bolt holes
- **WHEN** a plate has two 8 mm through holes with parallel axes
- **THEN** `data.groups` has one entry with `count: 2` whose `faces` are
  the two hole faces and whose `description` names an internal cylinder of
  radius 4 mm

### Requirement: Results can be filtered and capped
`list_faces` SHALL accept optional `surface_type` (one or more surface
types), `min_area_mm2` and `limit` (default 200, at least 1). Filters SHALL
apply before `limit`. `face_count` SHALL be the number of faces matching the
filters; `truncated` SHALL be true when `limit` cut the list. Groups and
`adjacent_faces` SHALL refer only to returned faces.

#### Scenario: Only cylinders
- **WHEN** `list_faces` is called with `surface_type: ["cylinder"]` on a
  plate with two holes
- **THEN** only the two hole faces are returned

#### Scenario: Limit
- **WHEN** a part has 300 faces and `list_faces` is called with no `limit`
- **THEN** 200 faces are returned, `data.face_count` is 300 and
  `data.truncated` is true

### Requirement: face_id identifies the same face across calls
`face_id` SHALL be an opaque string that identifies the same face in later
calls, including after rebuilds that keep the face. The adapter interface
SHALL be able to resolve a `face_id` back to its face; an id whose face no
longer exists, or from another document, SHALL resolve to an error naming
the problem, never to a different face.

#### Scenario: Same id on the next call
- **WHEN** `list_faces` is called twice on an unchanged part
- **THEN** each face has the same `face_id` both times

#### Scenario: Deleted face
- **WHEN** a face's feature is deleted and its old `face_id` is resolved
- **THEN** the result is an error saying the face no longer exists

### Requirement: list_faces fails clearly
`list_faces` SHALL return `status: "error"` (not raise) when no document is
active, when the active document is a drawing, when the part has no solid
body, or when an input is invalid (an unknown `surface_type`, a negative
`min_area_mm2`, a `limit` below 1, `component` on a part, a missing or
unknown `component` on an assembly).

#### Scenario: Assembly without a component
- **WHEN** `list_faces` is called with no `component` while an assembly is
  the active document
- **THEN** the response has `status: "error"` and lists the components to
  choose from

#### Scenario: Unknown surface type
- **WHEN** `list_faces` is called with `surface_type: ["blob"]`
- **THEN** the response has `status: "error"` and lists the accepted types

### Requirement: Every adapter layer exposes list_faces
The base adapter interface, circuit breaker, connection pool, mock adapter
and real adapter SHALL each expose `list_faces(surface_type=None,
min_area_mm2=None, limit=200, component=None)` returning the `data` payload
above. The mock adapter SHALL return the same shape for a canned part, and
for a component of a mock assembly, so tests run without SolidWorks.

#### Scenario: Mock part
- **WHEN** the mock adapter's `list_faces` is called after a part is
  created
- **THEN** it returns faces with every required field and a valid group
  structure

### Requirement: list_faces reads surface bodies

`list_faces` SHALL describe the faces of surface bodies as well as solid
bodies, solid bodies first, with `body_index` counting across both. Each
face SHALL carry `body` (the body's name) and `body_kind` (`solid` or
`surface`). A part with no body of either kind SHALL be reported as an
error.

#### Scenario: A part with only a surface

- **WHEN** the part holds one planar surface of 100 x 50 mm and no solid
- **THEN** `list_faces` returns one face with `body_kind: "surface"` and
  `area_mm2` 5000
