## MODIFIED Requirements

### Requirement: An edge flange is added on the edges given

`add_edge_flange` SHALL add an edge flange on each linear edge named by an
edge point in mm, with `length_mm`, `angle_deg` (default 90),
`length_reference` (`outer_virtual_sharp`, `inner_virtual_sharp`,
`tangent_bend`; default outer) and `position` (`material_inside`,
`material_outside`, `bend_outside`; default material inside), and an
optional `bend_radius_mm` overriding the part default. The flange SHALL
use the part's thickness. By default each edge SHALL get its own edge flange
feature; with `one_feature: true` every edge SHALL be in one edge flange
feature, so SOLIDWORKS mitres the corners where its flanges meet. An optional
`gap_mm` (not negative) SHALL set the gap between those mitred flanges, and an
optional `trim_side_bends` SHALL turn "Trim side bends" on or off; when
omitted, SOLIDWORKS' defaults SHALL apply.

#### Scenario: One flange on a plate edge

- **WHEN** it is called on a 60 mm edge of the 2 mm plate with
  `length_mm: 15`, `angle_deg: 90`
- **THEN** the part gains one edge flange and its bend count rises by one,
  and the body volume rises by more than zero

#### Scenario: Flanges closing the end of a channel

- **WHEN** it is called with `one_feature: true`, `gap_mm: 0.5` and
  `trim_side_bends: true` on the inner end edges of the web and both flanges
  of a 50 × 100 × 50 mm channel, 1.2 mm thick, with `length_mm: 15`
- **THEN** the part gains one edge flange feature with three bends, it is one
  solid body, the feature reads back a 0.5 mm gap with trim side bends on,
  and the volume added is less than three separate flanges would add

#### Scenario: A point on no edge

- **WHEN** an edge point lies more than 0.5 mm from every edge, or on a
  curved edge
- **THEN** the tool returns `status: "error"` naming that point, and the
  part is unchanged

#### Scenario: A negative gap

- **WHEN** `gap_mm` is negative
- **THEN** the tool returns `status: "error"` naming `gap_mm`, and the part
  is unchanged
