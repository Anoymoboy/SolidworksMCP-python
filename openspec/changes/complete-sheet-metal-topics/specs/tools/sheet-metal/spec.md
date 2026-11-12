## ADDED Requirements

### Requirement: The bend calculation can be chosen and changed

`create_base_flange` SHALL accept an optional `bend_calculation`, one of
`k_factor` (with `k_factor`), `bend_allowance` (with `bend_allowance_mm`),
`bend_deduction` (with `bend_deduction_mm`) or `bend_table` (with
`bend_table_path`), and an optional `gauge_table_path` with `gauge`. A value
that does not go with the chosen calculation SHALL be an error. When a gauge is
given, its thickness SHALL be used, and its radius unless `bend_radius_mm`
names another of the gauge's radii; the K-factor SHALL default to the table's.
`set_sheet_metal_bend_parameters` SHALL change an existing part's calculation
on every bend and on the part default, leaving thickness, radius and gauge
alone. Flanges and hems added later SHALL use the part's calculation.
`get_sheet_metal_parameters` SHALL report the calculation type, its value or
table, and the gauge table and gauge when one is used.

#### Scenario: Bend deduction drives the flat length

- **WHEN** a 2 mm L-bracket with 50 mm and 30 mm outer legs is built with
  `bend_calculation: bend_deduction` and `bend_deduction_mm: 3.5`
- **THEN** its flat length is 76.5 mm (50 + 30 − 3.5) within 0.01 mm and
  `get_sheet_metal_parameters` reports bend deduction 3.5

#### Scenario: Bend allowance drives the flat length

- **WHEN** the same bracket uses `bend_allowance_mm: 3.0`, 2 mm radius
- **THEN** its flat length is the two flat segments (50 − 4) + (30 − 4) plus
  3.0, i.e. 75 mm, within 0.01 mm

#### Scenario: Changing the calculation of an existing part

- **WHEN** the K 0.4 bracket is changed to `bend_deduction_mm: 3.5` and a
  15 mm edge flange is then added to its 50 mm leg
- **THEN** the flat length is 76.5 mm after the change and 88.0 mm
  (50 + 30 + 15 − 2 × 3.5) after the flange, within 0.01 mm

#### Scenario: A gauge from a gauge table

- **WHEN** the bracket is built from SOLIDWORKS' aluminium metric sample table,
  `gauge: "Gauge 14"`, without a thickness
- **THEN** it is 2 mm thick with R2 and K 0.5, and flattens to 76.71 mm

#### Scenario: A gauge that is not in the table

- **WHEN** `gauge` names a gauge the table does not list
- **THEN** the tool returns `status: "error"` listing the available gauges
  and the part is unchanged

### Requirement: A closed corner is added between flanges

`add_closed_corner` SHALL close the corner at each face named by a point in mm,
with `corner_type` (`butt`, `overlap`, `underlap`; default butt), `gap_mm` and
`overlap_ratio` (overlap and underlap only), and SHALL report the faces it
extended.

#### Scenario: Closing an open box corner

- **WHEN** it is called on one flange face at an open corner of a box built
  from a base flange and two edge flanges, `gap_mm: 0.1`
- **THEN** the part gains one closed corner feature, stays one body, and the
  volume added matches the extended flange area times thickness within 0.5 %

### Requirement: A jog is added along a sketched line

`add_jog` SHALL add a jog on the face named by a point, along a line given in
mm on that face, with `offset_mm`, `offset_reference` (`outside`, `inside`,
`overall`), `position` (`material_inside`, `material_outside`,
`bend_centerline`, `bend_outside`), `angle_deg` (default 90) and the fixed
side named by a point.

#### Scenario: A jog in a flat plate

- **WHEN** a 2 mm plate is jogged 10 mm (outside offset) along a line across it
- **THEN** the part gains a jog with two bends, its bend count rises by two,
  and the outside step measures 10 mm within 0.01 mm

### Requirement: A sketched bend is added along a line

`add_sketched_bend` SHALL bend the face named by a point along a line given in
mm, with the fixed side named by a point, `angle_deg`, `position`
(`bend_centerline`, `material_inside`, `material_outside`, `bend_outside`) and
an optional `bend_radius_mm`.

#### Scenario: Bending a plate in two

- **WHEN** a flat plate is bent 90° along a line through its middle
- **THEN** the part gains one sketched bend, its bend count rises by one and
  the volume is unchanged within 0.1 %

### Requirement: An edge flange can be added on a curved edge

`add_edge_flange` SHALL accept a point on a curved edge of a sheet metal part
and build the flange along that edge, its profile on a plane normal to the edge
at the point.

#### Scenario: A flange round a rolled edge

- **WHEN** it is called on the circular edge of a rolled base flange
- **THEN** the part gains one edge flange that follows the arc and stays one
  body

### Requirement: Bends can be unfolded and folded as features

`add_unfold` SHALL unfold the bends named by points (or every bend) about the
fixed face named by a point; `add_fold` SHALL refold them. Both SHALL report
the bends they changed, and features added between them SHALL be built on the
flat state.

#### Scenario: A cut across a bend

- **WHEN** a bend is unfolded, a cut is made across the flat bend region, and
  the bend is folded again
- **THEN** the part has an Unfold, the cut, and a Fold feature in that order,
  stays one body, and the cut follows the bend when folded

### Requirement: A solid part can be converted to sheet metal

`convert_to_sheet_metal` SHALL convert the solid body using the fixed face
named by a point, `thickness_mm` (or the body's own thickness), `bend_radius_mm`,
the bend edges named by points and optional rip edges and rip gap, and SHALL
report the bends it created.

#### Scenario: A shelled box becomes sheet metal

- **WHEN** an open-top box shelled to 1.5 mm is converted with its bottom face
  fixed and its four bottom edges as bends
- **THEN** the part has a Sheet-Metal feature, four bends, flattens without
  error, and the flat pattern area matches the hand calculation within 0.5 %

### Requirement: A forming tool can be placed on a face

`insert_forming_tool` SHALL place the forming tool part at a given path (or a
named tool from the installed Design Library's forming tools folder) on the
face named by a point, at a location in mm with `rotation_deg`, and an
optional `flip`. A path that is not a forming tool SHALL return an error.

#### Scenario: A louver on a plate

- **WHEN** the Design Library's louver is placed on a 2 mm plate
- **THEN** the part gains one form tool feature, stays one body, and the part
  still flattens

### Requirement: A hem can be inset from the edge ends

`add_hem` SHALL accept optional `inset_start_mm` and `inset_end_mm` (the hem
narrower than its edge) and an optional `miter_gap_mm` where hems on adjacent
edges meet. When SOLIDWORKS' API cannot build the inset directly, the tool
SHALL build the documented equivalent and say which route it used.

#### Scenario: sheet metal benchmark Q6 with its 2 mm insets

- **WHEN** Q6's two open hems are built with `inset_start_mm: 2` and
  `inset_end_mm: 2`
- **THEN** the part weighs 138.13 g within 0.05 g
