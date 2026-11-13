# Spec Delta

## ADDED Requirements

### Requirement: A 3D sketch can be drawn with lines in space

`create_3d_sketch` SHALL open a 3D sketch on the active part and return its
name. `add_3d_line` SHALL add a line between two `[x, y, z]` points (mm) to
the open 3D sketch and return the line's SOLIDWORKS segment name.
`exit_sketch` SHALL close a 3D sketch.

#### Scenario: A frame path

- **WHEN** a 3D sketch is opened and five lines are added (a 500 × 300 mm
  rectangle at z = 0 and a 400 mm line from the origin along z), then
  `exit_sketch` is called
- **THEN** the sketch holds five line segments named `Line1`…`Line5`, and
  no sketch is open

#### Scenario: No 3D sketch open

- **WHEN** `add_3d_line` is called with no sketch open
- **THEN** the tool returns `status: "error"` saying to call
  `create_3d_sketch` first

#### Scenario: A zero-length line

- **WHEN** the start and end points are the same
- **THEN** the tool returns an invalid-input error and adds nothing

### Requirement: The weldment profile library can be listed

`list_weldment_profiles` SHALL return the library folder and its profiles
as standards → types → sizes, for both library layouts (one file per type
with sizes as configurations, and one file per size). Optional `standard`
and `profile_type` filters SHALL narrow the result. It SHALL not change
any document.

#### Scenario: Sizes of a configured profile

- **WHEN** it is called with `standard: "ansi inch"`,
  `profile_type: "square tube"`
- **THEN** the sizes include `2 x 2 x 0.25`

#### Scenario: An unknown standard

- **WHEN** the standard is not in the library
- **THEN** the tool returns an invalid-input error naming the standards
  that exist

### Requirement: Structural members are built along sketch segments

`add_structural_member` SHALL build one Structural Member feature from a
named sketch, a profile (`standard`, `profile_type`, `size`), and `groups`.
Each group lists segment names and may set `corner_treatment` (`none` or
`miter`, default `miter`), `gap_within_group_mm`, `gap_other_groups_mm`
and `rotation_deg`. If the part is not yet a weldment, the
Weldment feature SHALL be added first. The payload SHALL hold the feature
name, `weldment_added`, the body count, the volume (mm³) and, per cut list
folder, its name, quantity and member length.

#### Scenario: A mitred frame with a leg

- **WHEN** it is called on the frame sketch above with ANSI inch square tube
  2 x 2 x 0.25, group 1 = the four rectangle lines (miter) and group 2 = the
  leg
- **THEN** the part has 5 bodies, the long members are 550.8 mm and the
  short ones 350.8 mm (outer miter length), and the leg is 374.6 mm
  (trimmed to the frame's top face)

#### Scenario: Gaps

- **WHEN** the same frame is built with `gap_within_group_mm: 5` on group 1
  and `gap_other_groups_mm: 10` on group 2
- **THEN** the long members measure 543.73 mm and the leg 364.6 mm, within
  0.05 mm

#### Scenario: A group that branches

- **WHEN** one group holds the rectangle and the leg
- **THEN** the tool returns `status: "error"` saying each group must be a
  chain without branches or a set of parallel segments, and nothing is
  built

#### Scenario: Unknown segment, profile or size

- **WHEN** a segment name is not in the sketch, or the standard, type or
  size is not in the library
- **THEN** the tool returns an invalid-input error naming the ones that
  exist, and the part is unchanged

#### Scenario: Butt corners are not offered by this tool

- **WHEN** `corner_treatment` is anything but `none` or `miter`
- **THEN** input validation rejects it

### Requirement: Members can be trimmed against each other

`trim_extend_members` SHALL add one Trim/Extend feature. It takes a
`corner_type` (`end_trim`, `end_miter`, `end_butt1`, `end_butt2`), points
(mm) on the bodies to trim, points on the boundary bodies or on one
boundary face (`boundary: "bodies" | "face"`), and an optional `gap_mm`.
The corner types take exactly one body to trim and one boundary body. The
payload SHALL hold the feature name, the body count, the volume and the
members' cut list lengths.

#### Scenario: Butt joint

- **WHEN** an L of two 2 x 2 tube members built with no corner treatment
  (400 mm along x, 300 mm along y) is trimmed `end_butt1`, x member against
  y member
- **THEN** the x member runs x 25.4..400 and the y member y -25.4..300

#### Scenario: A point on no member

- **WHEN** a point is more than 0.5 mm from every face
- **THEN** the tool returns an invalid-input error and adds nothing

### Requirement: An end cap closes a member's open end

`add_end_cap` SHALL cap the open end face at a point (mm). It takes
`thickness_mm`, `direction` (`outward` or `inward`), an inset given as
`offset_mm` or as `thickness_ratio` × the wall (default 0.5), and an
optional `chamfer_mm` on the cap's corners. It returns the feature and the
volume added.

#### Scenario: A 5 mm cap inset 3 mm

- **WHEN** a 300 mm 2 x 2 x 0.25 tube is capped at x = 300 with
  `thickness_mm: 5` and `offset_mm: 3`
- **THEN** the volume grows by 10035.2 mm³ within 0.5 mm³ and the cap spans
  x 300..305

### Requirement: A gusset stiffens the corner between two members

`add_gusset` SHALL add a gusset between two planar faces, each named by a
point (mm). It takes `profile` (`triangular` or `polygonal`), `leg1_mm`,
`leg2_mm`, `polygon_edge_mm` for a polygonal profile, `thickness_mm`,
`thickness_side` (`both`, `side1`, `side2`) and `location` (`mid`,
`start`, `end`).

#### Scenario: A triangular gusset

- **WHEN** the inner faces of a mitred L's corner get a 50 × 50 mm
  triangular gusset 5 mm thick
- **THEN** the volume grows by 6250 mm³ within 0.5 mm³, centred on the
  members' mid-plane

### Requirement: A structural member can be read and edited

`get_structural_member` SHALL return a member feature's profile (path,
standard, type, size) and each group's segment names, corner treatment,
gaps (mm) and rotation (degrees). It SHALL not change the part.

`edit_structural_member` SHALL change a named member feature's size, its
profile (standard, type and size), and per group (1-based `group`) its
corner treatment, gaps and rotation. Fields left out SHALL stay as they
are. The payload SHALL hold the member as read back after the edit and the
cut list lengths.

#### Scenario: A bigger tube

- **WHEN** the mitred 500 × 300 frame in 2 x 2 x 0.25 square tube is edited
  to `size: "3 x 3 x 0.25"`
- **THEN** the members measure 576.2 and 376.2 mm and the read-back size is
  `3 x 3 x 0.25`

#### Scenario: A size the profile does not have

- **WHEN** the size is not a configuration of the current profile file
- **THEN** the tool returns an invalid-input error naming the sizes it has,
  and the part is unchanged

#### Scenario: A group that does not exist

- **WHEN** `group` is larger than the member's group count
- **THEN** the tool returns an invalid-input error, and the part is
  unchanged

### Requirement: A sketch can be saved as a weldment profile in the library

`create_weldment_profile` SHALL save the active part's named 2D sketch as
`<library>/<standard>/<profile_type>/<size>.sldlfp`. It sets the DESCRIPTION
property: the given `description`, else "<PROFILE_TYPE> <SIZE>". It closes
the profile document. The payload SHALL hold the path, standard, type,
size and description.

#### Scenario: A custom tube used for a member

- **WHEN** a 40 × 20 mm rectangle with a 34 × 14 mm rectangle inside, on the
  Front plane, is saved as standard "mcp-test", type "flat tube", size
  "40 x 20 x 3", and a 300 mm member is built with it
- **THEN** `list_weldment_profiles` lists the size, the member's volume is
  97200 mm³ within 0.5 mm³, and its cut list folder is "FLAT TUBE 40 X 20 X 3"

#### Scenario: The size exists already

- **WHEN** the target file exists and `overwrite` is false
- **THEN** the tool returns an invalid-input error and writes nothing

#### Scenario: A name with a path character

- **WHEN** the standard, type or size contains `\ / : * ? " < > |`
- **THEN** input validation rejects it
