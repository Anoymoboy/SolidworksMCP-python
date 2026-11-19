# Spec Delta

## MODIFIED Requirements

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

## ADDED Requirements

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
