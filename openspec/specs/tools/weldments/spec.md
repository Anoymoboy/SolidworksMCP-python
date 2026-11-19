# tools/weldments Specification

## Purpose
Defines the weldment tools:
- `create_3d_sketch`, `add_3d_line` and `add_3d_arc` draw the frame path,
  and `get_sketch_lengths` reads its lengths;
- `list_weldment_profiles` and `create_weldment_profile` read and extend the
  profile library;
- `add_structural_member`, `get_structural_member` and
  `edit_structural_member` build, read and change members;
- `trim_extend_members`, `trim_members_to_plane`, `miter_corner`,
  `add_end_cap` and `add_gusset` finish the joints;
- `get_body_mass_properties` measures chosen members;
- `manage_cut_list` and `insert_weldment_cut_list` manage the cut list in the
  part and table it on a drawing.

## Requirements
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
gaps (mm), rotation (degrees), alignment and pierce point. It SHALL not
change the part.

`edit_structural_member` SHALL change a named member feature's size, its
profile (standard, type and size), and per group (1-based `group`) its
corner treatment, gaps, rotation, alignment and pierce point. Fields left
out SHALL stay as they are. The payload SHALL hold the member as read back
after the edit and the cut list lengths. When SOLIDWORKS refuses to take the
group list back through the `Groups` property, the edit SHALL commit the
groups as edited in place, and SHALL return an operation error only when
that fails too.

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

#### Scenario: Rotating an aligned member just added (benchmark Q17)

- **WHEN** the two WLDM1C legs of D3.SLDPRT, each a one-segment group
  aligned with a rail segment, are added and then edited to
  `rotation_deg: 180`
- **THEN** the edit succeeds and each leg's centre of mass moves 72 mm
  along its rail segment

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

### Requirement: The cut list folders can be listed and changed

`manage_cut_list` SHALL update the active part's cut list and report every
folder's name, body count, exclusion, quantity, length and description. It
SHALL set automatic cut list and automatic update when given, and for one
named `folder` rename it, set text properties on it, and exclude it from or
include it in the drawing's cut list table.

A weldment part that has no cut list folders yet SHALL not be refused: `automatic: true` SHALL turn on automatic cut list, update
it and report the folders it made. Without `automatic`, such a part SHALL
report an empty folder list and a message saying `automatic: true` creates
the folders. A part that is neither a weldment nor sheet metal and has no
cut list folders SHALL still be refused as having no cut list.
`get_cut_list_properties` SHALL find folders the same way.

#### Scenario: Rename, describe and exclude

- **WHEN** the mitred 500 x 300 frame with a 400 mm leg in ANSI inch square
  tube 2 x 2 x 0.25 has its first folder renamed "Long rails" with FINISH
  "PAINT BLACK", and the leg's folder excluded
- **THEN** the folders are Long rails (2 x 550.8 mm), the second (2 x 350.8
  mm) and the leg's (1 x 374.6 mm, excluded), the changed folder's
  properties include FINISH, and the name survives a rebuild

#### Scenario: A clashing or unknown folder

- **WHEN** `rename_to` is another folder's name, or `folder` names no folder
- **THEN** the tool returns an invalid-input error naming the folders, and
  nothing changes

#### Scenario: Creating the cut list with the Automatic option (benchmark Q21)

- **WHEN** the benchmark's E.SLDPRT, a weldment with automatic cut list off and
  no cut list folders, is given `automatic: true`
- **THEN** automatic is on, the cut list has folders, and the folder holding
  the right-hand end X-brace has 4 bodies

#### Scenario: No folders yet and no automatic

- **WHEN** the same part is given no input
- **THEN** the result is a success with `folders: []` and a message saying
  `automatic: true` creates the folders

### Requirement: The cut list table can be put on a drawing

`insert_weldment_cut_list` SHALL insert the weldment cut list table for a
named view of a weldment part on the active drawing, with the install's
`cut list.sldwldtbt` unless a template is given, and SHALL report the
columns, the rows' cell text and the table's box on the sheet.

#### Scenario: The frame's table

- **WHEN** the frame above, with its leg's folder excluded, is saved and a
  view of it is placed on a new drawing
- **THEN** the table's columns are ITEM NO., QTY., DESCRIPTION and LENGTH,
  its rows are 2 x 550.8 and 2 x 350.8 mm with no row for the leg, and it
  lies on the sheet

#### Scenario: An unknown view

- **WHEN** `view_name` names no view on the drawing
- **THEN** the tool returns a not-found error listing the views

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
SHALL be an error, unless `extend` is true.

With `gap_mm` (default 0) the cut SHALL be made `gap_mm` from the plane
towards the kept side. With `extend: true` each chosen member SHALL first be
lengthened along its own axis, at the end facing the plane, until its whole
end lies past the cut, so the member ends flush with the cut plane with no
uncut notches. A member that lies parallel to the plane SHALL be an
invalid-input error.

#### Scenario: The benchmark's legs (Q4)

- **WHEN** the four legs are cut at the bottom rails' top face and the top
  rails' bottom face
- **THEN** the part weighs 94379 g (±1)

#### Scenario: A 45° diagonal butted 4 mm off two rails (benchmark Q11)

- **WHEN** the short WLDM1C diagonal on Line13 of B.SLDPRT (rotated 90°) is
  trimmed with `extend: true` and `gap_mm: 4` against the inner faces of
  the two rails it meets
- **THEN** the diagonal is 440,012.8 mm³ (±1), with no notches, and the
  part weighs 16209.73 g (±0.01)

#### Scenario: A gap without extend

- **WHEN** a member is cut at a rail face with `gap_mm: 3`
- **THEN** the member's end lies 3 mm from that face, on the kept side

### Requirement: Members meeting at a point can share one mitred corner

`miter_corner` SHALL join two or more members whose segments share an end
point in one mitred corner: each member is bounded by the plane bisecting
it with every other member there. Members ending short of the corner SHALL
be extended to it first. Segments that do not share an end point SHALL be
an invalid-input error.

With `gap_mm` (default 0) each member SHALL be set back `gap_mm / 2` from
every bisecting plane, so each pair of mitred faces is `gap_mm` apart.
A member whose end at the corner was already cut at an angle (for example by
its group's corner treatment) SHALL be squared off past that cut and then
extended to the corner, not refused.

#### Scenario: The benchmark's three-member corner (Q5)

- **WHEN** the front-left leg and the two top rails at its top corner are
  mitred together
- **THEN** the leg weighs 4602 g (±1)

#### Scenario: A three-member miter with a 3 mm gap on pre-mitred rails (benchmark Q9)

- **WHEN** in the benchmark's Q8 frame (B.SLDPRT, WLDM2C, top rails mitred with a
  3 mm gap) leg Line7 and rails Line3 and Line4 are mitred at
  (0, 600, −1400) with `gap_mm: 3`
- **THEN** the leg is 240,457.50 mm³ (±1) and weighs 649.24 g in 1060 Alloy

#### Scenario: No gap

- **WHEN** the same corner is mitred with the rails' group corner treatment
  set to none and no gap
- **THEN** the leg is 241,323 mm³ (±1), as before this change

### Requirement: The mass of chosen bodies can be measured

`get_body_mass_properties` SHALL return the mass, volume and centre of mass
of each body given by a point on it, or of every solid body when none is
given, and their total.

#### Scenario: One leg

- **WHEN** one point on the front-left leg is given
- **THEN** only that leg's mass is returned, not the part's
### Requirement: A member can choose its profile's pierce point

`add_structural_member` and `edit_structural_member` SHALL accept a
member-level `pierce_point` (it applies to every group of the feature):
`center` (the default, the profile sketch's
origin), a named point of the profile outline's bounding box (`top_mid`,
`bottom_mid`, `left_mid`, `right_mid`, `top_left`, `top_right`,
`bottom_left`, `bottom_right`), or `[u, v]` in mm in the profile sketch's
coordinates. The path segment SHALL pass through that point of the profile.
A point outside the profile's bounding box SHALL be an invalid-input error.
`get_structural_member` SHALL read the pierce point back.

#### Scenario: Legs pierced at a short side's midpoint (benchmark Q17)

- **WHEN** legs A and B of D3.SLDPRT are built from WLDM1C with
  `pierce_point: bottom_mid`, the 72 mm side aligned with lower segments 1
  and 2, and trimmed flush to the rails
- **THEN** the part's centre of mass is (453.20, 185.44, −1249.38) (±0.01)

#### Scenario: A diagonal sitting on one side of its line (benchmark Q19)

- **WHEN** a WLDM2C member is built on the new diagonal line of Q19 with
  `pierce_point: bottom_mid`, aligned with segment 1, and trimmed flush
- **THEN** the member weighs 3016.65 g (±0.01)

#### Scenario: A point off the profile

- **WHEN** `pierce_point` is `[500, 0]` for a 46 × 72 profile
- **THEN** the tool returns an invalid-input error and the part is unchanged
