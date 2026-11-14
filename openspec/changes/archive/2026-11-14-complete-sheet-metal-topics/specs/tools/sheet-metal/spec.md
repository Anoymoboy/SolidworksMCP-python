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

`add_closed_corner` SHALL close the corner at each flange end face named by a
point in mm (the faces that get extended), with `corner_type` (`butt`,
`overlap`, `underlap`; default overlap, as SOLIDWORKS), `gap_mm`, `overlap_ratio` (overlap and
underlap only) and `open_bend_region`, and SHALL report the faces it extended.
A point that is not on a planar end face of a flange SHALL be an error naming
it. When SOLIDWORKS builds no corner (for example on a one-feature mitred edge
flange) the tool SHALL return an error that says the flanges must be separate
features, and the part SHALL be unchanged.

#### Scenario: Closing an open box corner with an underlap

- **WHEN** it is called with `corner_type: underlap`, `gap_mm: 0.1` on the end
  face of one flange at the open corner of a 2 mm box built from a base flange
  and two separate edge flanges
- **THEN** the part gains one closed corner feature and stays one body, the
  extended end face lies 0.1 mm (within 0.005 mm) from the other flange's
  inner face, and the other flange is unchanged

#### Scenario: Closing an open box corner with an overlap

- **WHEN** it is called with `corner_type: overlap`, `gap_mm: 0.1` on the same
  corner
- **THEN** the extended end face is flush with the other flange's outer face
  and the other flange ends 0.1 mm (within 0.005 mm) from the extended
  flange's inner face

#### Scenario: Corner type and gap read back

- **WHEN** it is called with `corner_type: underlap`, `gap_mm: 0.2`,
  `overlap_ratio: 1`, `open_bend_region: true`
- **THEN** the corner feature's data reads back underlap, 0.2 mm, ratio 1 and
  open bend region on

#### Scenario: Faces that are not flange end faces

- **WHEN** a point lies on no face, or on an end face with no flange to meet
- **THEN** the tool returns `status: "error"` and the part has no new feature

### Requirement: A jog is added along a sketched line

`add_jog` SHALL add a jog on the face named by a point, along a line given in
mm on that face, with `offset_mm`, `offset_reference` (`outside`, `inside`,
`overall`), `position` (`material_inside` by default, `material_outside`,
`bend_centerline`, `bend_outside`), `angle_deg` (default 90, at most 90),
`flip_direction` and the fixed side named by a point. Because SOLIDWORKS' Jog
feature cannot be built through its API, the jog SHALL be built as two
opposite sketched bends, the second placed from the part's bend calculation so
the offset is exact, and the result SHALL say so (`route`). A part on a bend
table, or an offset too small for the two bends, SHALL be an error that leaves
the part unchanged; if the second bend fails, the first SHALL be removed.

#### Scenario: A jog in a flat plate

- **WHEN** a 2 mm plate is jogged 10 mm (outside offset) along a line across it,
  at 90° and at 45°
- **THEN** the part gains two sketched bends, its bend count rises by two, its
  volume is unchanged, and the outside step measures 10 mm within 0.01 mm

#### Scenario: An offset too small for the bends

- **WHEN** the same plate (R2) is jogged 3 mm
- **THEN** the tool returns `status: "error"` naming the smallest offset
  (6 mm) and the part has no new bend

### Requirement: A sketched bend is added along a line

`add_sketched_bend` SHALL bend the face named by a point along a line given in
mm, with the fixed side named by a point, `angle_deg`, `position`
(`bend_centerline` by default, `material_inside`, `material_outside`,
`bend_outside`), an optional `bend_radius_mm` and `flip_direction`. When no
bend builds, the sketch it made SHALL be deleted and the tool SHALL return an
error.

#### Scenario: Bending a plate in two

- **WHEN** a flat plate is bent 90° along a line through its middle
- **THEN** the part gains one sketched bend, its bend count rises by one and
  the volume is unchanged within 0.1 %

### Requirement: A curved edge is refused with the reason

`add_edge_flange` SHALL refuse a point on a curved edge as invalid input,
saying that SOLIDWORKS builds no flange along a curved edge through its API
(edge, miter and swept flanges were tried, design.md phase 3).

#### Scenario: The round end of a plate

- **WHEN** it is called on the R30 end of a flat D-shaped plate
- **THEN** the tool returns an invalid-input error that says the edge is
  curved and adds nothing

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
named by a point, `thickness_mm`, `bend_radius_mm`,
`reverse_thickness`, the bend edges named by points, `rip_gap_mm` and
`corner_type` for the rips (default open butt), and SHALL report the bends it
created. Rip edges SHALL be found by SOLIDWORKS from the bend edges, not
selected. Success SHALL be judged by the part gaining a Sheet-Metal feature
and keeping a body, not by the API's return value.

#### Scenario: Converting with a False return value

- **WHEN** SOLIDWORKS reports the conversion as failed but the part has
  gained a Sheet-Metal feature and kept its body
- **THEN** the tool returns `status: "success"` with the bends it created

#### Scenario: A shelled box becomes sheet metal

- **WHEN** an open-top box shelled to 1.5 mm is converted with its bottom face
  fixed and its four bottom edges as bends
- **THEN** the part has a Sheet-Metal feature, four bends, flattens without
  error, and the flat pattern's extents match the hand calculation within
  0.01 mm

### Requirement: A forming tool can be placed on a face

`insert_forming_tool` SHALL place the forming tool part at a given path (or a
named tool from the installed Design Library's forming tools folder) on the
face named by a point, the tool's centre at that point, with `rotation_deg`
and an optional `flip`. A path that is not a forming tool SHALL return an
error.

#### Scenario: A louver on a plate

- **WHEN** the Design Library's louver is placed on a 2 mm plate
- **THEN** the part gains one form tool feature, stays one body, and the part
  still flattens

### Requirement: A forming tool can be patterned

`pattern_forming_tool` SHALL repeat a form tool feature `count` times (the
original included) along a direction at `spacing_mm`, as a linear pattern
feature along a straight edge of the part that runs in that direction, and
SHALL report the route it used (`linear_pattern`). A direction no straight
edge runs along SHALL return an error.

#### Scenario: A row of louvers

- **WHEN** a louver on a plate is patterned 3 times at 30 mm spacing
- **THEN** the part has three louvers, stays one body, and its volume change
  is three times one louver's within 0.5 %

### Requirement: An edge flange can be offset and its profile edited

`add_edge_flange` SHALL accept optional `start_offset_mm` and `end_offset_mm`
(the flange shorter than its edge at each end). `edit_flange_profile` SHALL
change an existing edge flange, named by feature, to new start/end offsets, a
new length, or a polygon profile given as `[u, v]` mm (along the edge from
its start, and away from it), and set a custom relief type (`rectangular`,
`obround`, `tear`) and size. Offsets are measured from the edge's start, its
end with the lower coordinate along it. Each change SHALL rebuild the part or
return an error and leave the flange as it was.

#### Scenario: An offset flange

- **WHEN** a 40 mm flange on a 100 mm edge is added with `start_offset_mm: 10`
  and `end_offset_mm: 20`
- **THEN** the flange is 70 mm wide and the volume added matches
  70 × 40 × thickness plus the bend within 0.5 %

#### Scenario: A trapezoid profile

- **WHEN** a flange's profile is edited to a trapezoid
- **THEN** the volume added matches the trapezoid area times thickness plus
  the bend within 0.5 %

### Requirement: One flange can have its own bend radius

`set_bend_radius` SHALL set the bend radius of one flange, named by feature,
and optionally its own bend allowance (any `bend_calculation` of
`create_base_flange`), leaving the part default and other bends alone.

#### Scenario: One bend at a different radius

- **WHEN** one flange of an L-bracket gets R5 and K 0.5
- **THEN** the flat length matches the hand calculation for that bend within
  0.01 mm and `get_sheet_metal_parameters` still reports the part default

### Requirement: A gauge table can be applied to an existing part

`apply_gauge_table` SHALL apply a gauge table and gauge (and one of its radii)
to an existing sheet metal part's base flange. When SOLIDWORKS can list the
gauges but not read their values (an `.xls` table without a working Excel),
the tool SHALL read the table itself, set the thickness, radius and bend values
directly, and say it did so.

#### Scenario: A gauge on a bracket

- **WHEN** the aluminium metric sample table's `Gauge 14` is applied to a
  3 mm bracket
- **THEN** it becomes 2 mm thick with the gauge's radius and K-factor and
  stays one body

### Requirement: A flat pattern can be checked

`check_flat_pattern` SHALL report the flat pattern's extents along each axis in
mm and whether the flat outline overlaps itself (its outline crosses
itself; SOLIDWORKS flattens such a part without a warning), naming the
overlapping features when it does, and SHALL return the part to its folded
state.

#### Scenario: Overlapping flanges in the flat

- **WHEN** a part whose flanges overlap when flattened is checked
- **THEN** it reports the overlap and the flat extents match a measured flat
  within 0.01 mm

### Requirement: A hem can be inset from the edge ends

`add_hem` SHALL accept optional `inset_start_mm` and `inset_end_mm` (the hem
narrower than its edge) and an optional `miter_gap_mm` where hems on adjacent
edges meet. SOLIDWORKS' hem has no offsets, so the tool SHALL split the
edge at the insets with a split line and hem the middle edge, and SHALL
report the route it used (`width_route`: `split_line`, or `full_edge` without
insets) and each hemmed edge's ends. Insets that leave no edge SHALL return an
error without changing the part.

#### Scenario: sheet metal benchmark Q6 with its 2 mm insets

- **WHEN** Q6's two open hems are built with `inset_start_mm: 2` and
  `inset_end_mm: 2`
- **THEN** the part weighs 138.13 g within 0.05 g
