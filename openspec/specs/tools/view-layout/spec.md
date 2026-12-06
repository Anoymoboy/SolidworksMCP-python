# tools/view-layout Specification

## Purpose
Lets an agent lay out a drawing sheet: move views, line them up and give
one view its own scale, each read back.

## Requirements
### Requirement: Views are moved, aligned and scaled
The server SHALL register `move_drawing_view` (`view`, `position_mm`,
optional `break_alignment`), `align_drawing_view` (`view`, `to_view`,
`direction` horizontal, vertical or none) and `set_view_scale` (`view`,
`scale` as a ratio, a number or "sheet"). Each SHALL reply with the view
read back. A projected view kept in line with its parent SHALL be reported
in `held_by_alignment`; a free view that does not move, a failed alignment
or scale, an unknown view and bad arguments SHALL be errors.

#### Scenario: Moving a front view and its projection
- **WHEN** a front view with a projection to its right is moved
- **THEN** the projection moves with it and the reply lists both centres

#### Scenario: A detail at twice the sheet scale
- **WHEN** a view is set to "2:1"
- **THEN** it reads 2:1, no longer follows the sheet scale, and "sheet"
  puts it back

### Requirement: Every adapter layer exposes the layout methods
The base adapter interface, circuit breaker, connection pool, mock adapter
and real adapter SHALL each expose `move_drawing_view`,
`align_drawing_view` and `set_view_scale`, the mock with the same names
and errors.

#### Scenario: Mock move
- **WHEN** the mock moves a view to (250, 60)
- **THEN** its centre reads (250, 60)
