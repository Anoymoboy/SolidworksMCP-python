# Spec Delta

## MODIFIED Requirements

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
