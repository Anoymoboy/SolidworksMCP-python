# tools/component-patterns Specification

## Purpose
Lets an agent repeat and mirror assembly components, each new instance's
position read back.

## Requirements
### Requirement: Components are patterned and mirrored
The server SHALL register `pattern_components_linear` (`components`,
`edge_point_mm`, `count`, `spacing_mm`, optional `reverse`),
`pattern_components_circular` (`components`, `axis_edge_point_mm`,
`count`, optional `angle_deg`) and `mirror_components` (`components`,
`plane`). Each SHALL reply with the feature made and every new instance's
centre of mass. An unknown component or plane, a point on no edge, a bad
count, spacing or angle, a document that is not an assembly, and a pattern
or mirror that adds the wrong number of instances SHALL be errors.

#### Scenario: A block patterned and mirrored
- **WHEN** a block centred at x = 50 mm is patterned 3 at 60 mm along an
  edge, 4 round a vertical edge, and mirrored about the Right Plane
- **THEN** the new centres are 60 and 120 mm along x, 25 mm from the axis,
  and at x = -50 mm

### Requirement: Every adapter layer exposes the pattern methods
The base adapter interface, circuit breaker, connection pool, mock adapter
and real adapter SHALL each expose `pattern_components_linear`,
`pattern_components_circular` and `mirror_components`, the mock with the
same names and errors.

#### Scenario: Mock pattern
- **WHEN** the mock patterns one component 3 in all
- **THEN** two components are added
