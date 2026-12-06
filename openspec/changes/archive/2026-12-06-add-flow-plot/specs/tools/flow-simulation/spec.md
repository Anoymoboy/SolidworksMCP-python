# Spec Delta

## ADDED Requirements

### Requirement: Flow results are drawn on a plane
The server SHALL register `export_flow_plot` (`quantity`, `plane` xy, yz or
xz, `offset_mm`, `bounds_mm`, `output_path` .png, optional `pixels` and
`project`). It SHALL write a PNG colour map of the quantity over the plane
from the project's latest solve, sampled in a child process, and return the
range drawn and the share of the plane in the fluid. A plane that misses the
fluid, bad bounds, size or path SHALL be errors.

#### Scenario: Velocity along a pipe
- **WHEN** the solved 10 mm pipe is drawn on the xy plane through its axis
  over a 12 x 204 mm frame
- **THEN** the PNG's maximum matches `get_flow_field`'s and about 80 % of it
  is fluid
