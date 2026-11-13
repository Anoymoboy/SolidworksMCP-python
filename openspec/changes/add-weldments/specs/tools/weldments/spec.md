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
