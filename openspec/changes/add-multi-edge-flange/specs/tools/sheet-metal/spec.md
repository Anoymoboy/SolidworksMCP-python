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

## ADDED Requirements

### Requirement: A miter flange runs along a chain of edges

`add_miter_flange` SHALL add one miter flange feature along the edges named
by `edge_points_mm` (one point in mm on each edge, straight or curved, in
order), with the profile line `profile_mm` (a start at an end vertex of the
first edge, and an end setting the flange's direction and length). It SHALL
sketch the profile on a plane perpendicular to the first edge through that
vertex, and SHALL take `gap_mm` (rip gap, not negative, default 0.1),
`trim_side_bends` (default off), `position` (`material_inside`,
`material_outside`, `bend_outside`; default material inside) and an optional
`bend_radius_mm`. When SOLIDWORKS builds no flange, the tool SHALL delete the
plane and sketch it made and return `status: "error"`.

#### Scenario: Closing the ends of a channel

- **WHEN** it is called on each end of the 50 × 100 × 50 mm channel, 1.2 mm
  thick with R1 bends and 180 mm long, with the five outer edges of that end
  (flange, bend, web, bend, flange), the profile from the open end of the
  bottom flange 15 mm inwards, `gap_mm: 0.5` and `trim_side_bends: true`
- **THEN** each call adds one miter flange and 2577.18 mm³ (± 0.5), the part
  stays one solid body, and the feature reads back a 0.5 mm gap with trim side
  bends on

#### Scenario: sheet metal benchmark Q1

- **WHEN** that part also gets the 20 × 40 mm octagon cut in its web and six
  4 mm holes in its end frames, and 1060 Alloy
- **THEN** `get_mass_properties` reports 125.60 g (± 0.05)

#### Scenario: A profile away from the first edge's end

- **WHEN** the profile does not start within 0.5 mm of an end of the first edge
- **THEN** the tool returns `status: "error"` saying the profile must start at
  an end of the first edge, and the part is unchanged
