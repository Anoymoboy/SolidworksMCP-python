## ADDED Requirements

### Requirement: Weld symbols, datum targets and layers
The server SHALL register `add_weld_symbol` (`view`, `edge_point_mm`,
`symbol`, `size`, `length`, `side` arrow, other or both, `field_weld`,
`all_around`), `add_datum_target` (`view`, `point_mm`, `label`),
`add_drawing_layer` (`name`, `description`, `color`, `visible`, `current`)
and `list_drawing_layers`. Each SHALL read back what it set: the weld
texts per side and both flags, the view's datum target count, and the
layer's colour, visibility and whether it is current. A point on no edge,
an unknown symbol or side, a malformed target label and a layer name in
use SHALL be errors. Every adapter layer SHALL expose them.

#### Scenario: A fillet weld on both sides
- **WHEN** a 5 x 50 fillet weld goes on both sides of a plate edge with
  the field-weld flag and all around
- **THEN** both sides read "5", fillet, "50" and both flags read set

#### Scenario: A hidden current layer
- **WHEN** a red layer "Welds" is added hidden and current
- **THEN** it reads [255, 0, 0], hidden and current; adding "Welds" again
  is refused
