# Spec Delta

## ADDED Requirements

### Requirement: Sweeps take guide curves and an orientation

`create_swept_surface` SHALL accept `guide_curves` (sketch or curve names),
`guide_edge_points_mm` (a point on each model edge used as a guide) and
`orientation` (`follow_path`, `keep_normal_constant`,
`follow_path_and_first_guide`, `follow_first_and_second_guide`; default
`follow_path`). The guide-based orientations SHALL be refused with an
invalid-input error when fewer guides than they need are given.

#### Scenario: A sweep guided by a model edge

- **WHEN** a profile line hangs from the end of a surface's edge, a path
  runs under that edge, and `create_swept_surface` gets the edge as a guide
  with `orientation: keep_normal_constant`
- **THEN** the new surface's top edge follows the guide edge

#### Scenario: A guide orientation without guides

- **WHEN** `orientation` is `follow_first_and_second_guide` and one guide
  is given
- **THEN** the tool returns an invalid-input error and builds nothing

### Requirement: Surface fillets take a profile

`add_surface_fillet` SHALL accept `profile` (`circular`,
`curvature_continuous`, `conic_rho`; default `circular`) and, for
`conic_rho`, `rho` between 0 and 1 exclusive. When a face fillet builds
nothing and its face sets lie on different bodies, the error SHALL say so
and suggest knitting them and filleting the shared edge.

#### Scenario: A curvature-continuous edge fillet

- **WHEN** two knitted surfaces share an edge and `add_surface_fillet` gets
  that edge with `profile: curvature_continuous` and 3 mm
- **THEN** a Fillet feature is built whose definition reads back
  curvature continuous

### Requirement: Surface bodies can be mirrored

`mirror_surface` SHALL mirror one or more surface bodies about a named
plane. With `knit` (default true) the copy SHALL be knitted to the
original, so a half shell mirrored on its open seam becomes one body.

#### Scenario: Mirror a half shell

- **WHEN** a surface body has an open edge on the Front plane and
  `mirror_surface` mirrors it about the Front plane
- **THEN** one surface body remains, with twice the area

### Requirement: Edges can be listed with their geometry

`list_edges` SHALL be read-only and describe every edge of the active
part's solid and surface bodies, or of one named body. Each edge SHALL
carry `index`, `body`, `body_kind`, `curve` (`line`, `circle`, `other`),
`start_mm`, `mid_mm`, `end_mm`, `length_mm` (the true length) and `open`
(true when one face uses it). `samples` (0-200) SHALL add that many points
along each edge; `open_only` SHALL keep only open edges.

#### Scenario: The open edges of a planar surface

- **WHEN** a part holds one 100 x 50 mm planar surface and `list_edges` is
  called with `open_only: true`
- **THEN** four edges are returned, all open, with lengths 100, 50, 100
  and 50 mm

### Requirement: A sketch picture's outline can be traced

`trace_sketch_picture` SHALL be read-only. Given a sketch holding a
picture, it SHALL return the picture's size and pixel size and the
outline of its ink pixels seen from `side` (`bottom`, `top`, `left`,
`right`), as points in sketch mm and in part mm. `threshold`, `pixel_box`
and `max_points` SHALL control what counts as ink, where to look and how
many points come back.

#### Scenario: No picture

- **WHEN** the named sketch holds no picture
- **THEN** the tool returns an error that says so
