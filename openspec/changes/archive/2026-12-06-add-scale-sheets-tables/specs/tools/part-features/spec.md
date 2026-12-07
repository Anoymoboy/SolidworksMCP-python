## ADDED Requirements

### Requirement: Scaling a part
The server SHALL register `scale_body` (`factor` one number or [x, y, z],
0.001 to 1000, `about` origin or centroid), judged by the volume: it SHALL
report an error when the volume did not change by the product of the
factors. Every adapter layer SHALL expose it.

#### Scenario: A box scaled per axis
- **WHEN** a 20 x 10 x 30 mm box is scaled (1, 2, 3) about its centroid
- **THEN** its volume goes from 6 000 to 36 000 mm^3
