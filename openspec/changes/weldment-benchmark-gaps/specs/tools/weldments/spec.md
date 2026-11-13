# Spec Delta

## ADDED Requirements

### Requirement: A 3D sketch can hold arcs

`add_3d_arc` SHALL add a circular arc to the open 3D sketch through
`start_mm`, `through_mm` and `end_mm` and return its segment name, length,
centre and radius. Coincident or collinear points SHALL be refused as
invalid input before SOLIDWORKS is called.

#### Scenario: The benchmark's base semicircle

- **WHEN** an arc runs from (1700, 0, 0) through (2200, 0, -500) to
  (1700, 0, -1000)
- **THEN** the segment is `Arc1`, 1570.80 mm long, centred at
  (1700, 0, -500), radius 500

#### Scenario: Collinear points

- **WHEN** the three points lie on one line
- **THEN** the tool returns an invalid-input error and adds nothing

### Requirement: A sketch's segment lengths can be read

`get_sketch_lengths` SHALL return every segment of a named sketch (name,
type, length in mm, construction flag), the total length, and the total
without construction geometry.

#### Scenario: The benchmark's Q2 sketch

- **WHEN** the twelve-segment frame sketch of the sample benchmark is read
- **THEN** the total is 13924.58 mm

### Requirement: Groups can butt their corners and align their profile

`add_structural_member` and `edit_structural_member` SHALL accept
`corner_treatment` `butt1` and `butt2` and, per group,
`align_with_segment` (a segment of the path sketch) with `align_axis`
(`horizontal` or `vertical`). `get_structural_member` SHALL read the
alignment back.

#### Scenario: End Butt1 on a rectangle

- **WHEN** a 500 × 300 rectangle in 2 × 2 × 0.25 tube is built with
  `butt1`
- **THEN** one member at each corner runs through it and the other stops at
  its face (member spans -25.4..474.6 and 25.4..525.4)

#### Scenario: A leg's vertical axis along segment #1

- **WHEN** a slanted WLDM-EX1 leg is aligned with the base line along x,
  `align_axis` `vertical`
- **THEN** the profile's 90 mm side lies along x

### Requirement: Members can be trimmed flat at a plane

`trim_members_to_plane` SHALL cut the chosen member bodies at a plane given
as a flat face (`face_point_mm`, keeping the side the face looks toward)
or as `point_mm` and `normal` (keeping the side the normal points to),
leaving every other body unchanged. A member the plane does not cross
SHALL be an error.

#### Scenario: The benchmark's legs (Q4)

- **WHEN** the four legs are cut at the bottom rails' top face and the top
  rails' bottom face
- **THEN** the part weighs 94379 g (±1)

### Requirement: Members meeting at a point can share one mitred corner

`miter_corner` SHALL join two or more members whose segments share an end
point in one mitred corner: each member is bounded by the plane bisecting
it with every other member there. Members ending short of the corner SHALL
be extended to it first. Segments that do not share an end point SHALL be
an invalid-input error.

#### Scenario: The benchmark's three-member corner (Q5)

- **WHEN** the front-left leg and the two top rails at its top corner are
  mitred together
- **THEN** the leg weighs 4602 g (±1)

### Requirement: The mass of chosen bodies can be measured

`get_body_mass_properties` SHALL return the mass, volume and centre of mass
of each body given by a point on it, or of every solid body when none is
given, and their total.

#### Scenario: One leg

- **WHEN** one point on the front-left leg is given
- **THEN** only that leg's mass is returned, not the part's

## MODIFIED Requirements

### Requirement: Members can be trimmed against each other

`trim_extend_members` SHALL add one Trim/Extend feature. It takes a
`corner_type` (`end_miter`, `end_butt1`, `end_butt2`), a point (mm) on the
body to trim and a point on the boundary body, and an optional `gap_mm`.
`end_trim` SHALL be refused as invalid input naming
`trim_members_to_plane`, because the API's end trim changes no member. The
payload SHALL hold the feature name, the body count, the volume and the
members' cut list lengths.

#### Scenario: Butt joint

- **WHEN** an L of two 2 x 2 tube members built with no corner treatment
  (400 mm along x, 300 mm along y) is trimmed `end_butt1`, x member against
  y member
- **THEN** the x member runs x 25.4..400 and the y member y -25.4..300

#### Scenario: End trim

- **WHEN** `corner_type` is `end_trim`
- **THEN** the tool returns an invalid-input error that names
  `trim_members_to_plane`, and adds no feature

#### Scenario: A point on no member

- **WHEN** a point is more than 0.5 mm from every face
- **THEN** the tool returns an invalid-input error and adds nothing
