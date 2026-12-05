# tools/drawing-balloons-auxiliary Specification

## Purpose
Lets an agent balloon an assembly view's components and add an auxiliary
view square to an angled edge, each read back from the drawing.

## Requirements
### Requirement: Balloons on an assembly view
The server SHALL register `add_balloons` (`view`, optional `layout` square,
circular, top, bottom, left or right, `ignore_multiple`). It SHALL balloon
the view's components and reply with each balloon added (its `item`
number) and their `count`, read back from the drawing. An
unknown view, a view with no components to balloon, or a call that adds no
balloon SHALL be an error with nothing added.

#### Scenario: A two-part assembly
- **WHEN** a drawing view of an assembly of a plate and a block is
  ballooned
- **THEN** two balloons are added, numbered 1 and 2

### Requirement: An auxiliary view from an edge
The server SHALL register `create_auxiliary_view` (`view`, `edge_point_mm`,
optional `label`, `flip`, `position_mm`). It SHALL make a view square to the
edge picked by the model point and reply with the view as the other view
tools do (`type` `auxiliary`, `parent`, `scale`, `position_mm`,
`outline_mm`). A point on no edge of the view SHALL be an error naming it,
with nothing added.

#### Scenario: An angled face at true size
- **WHEN** a part with a 45 degree chamfer face is shown in a front view and
  `create_auxiliary_view` picks the chamfer's edge
- **THEN** the reply's `type` is `auxiliary`, its `parent` the front view

### Requirement: Every adapter layer exposes balloons and auxiliary views
The base adapter interface, circuit breaker, connection pool, mock adapter
and real adapter SHALL each expose `add_balloons` and
`create_auxiliary_view`, the mock with the same names and errors.

#### Scenario: Mock balloons
- **WHEN** the mock balloons a view of an assembly with two components
- **THEN** it reports two balloons, 1 and 2
