# tools/bounding-box Specification

## Purpose
Lets an agent fit a bounding box to a part and read its size.

## Requirements
### Requirement: A bounding box is added and measured
The server SHALL register `add_bounding_box` (optional `plane`,
`include_hidden_bodies`, `include_surfaces`) for the active part. Without a
plane it SHALL fit the smallest box; with one, a box square to that plane.
It SHALL reply with the feature name, the fit, and the length, width,
thickness and volume read back from the configuration properties the
feature writes. A part that already has a box, an unknown or blank plane,
and a document that is not a part SHALL be errors.

#### Scenario: A turned bar
- **WHEN** a 40 x 10 x 5 mm bar turned 30 degrees on Front Plane gets a box
- **THEN** the best fit reads 40 x 10 x 5 mm and 2000 mm3, and a box square
  to Top Plane reads 39.64 x 28.66 x 5 mm and 5680.61 mm3

### Requirement: Every adapter layer exposes add_bounding_box
The base adapter interface, circuit breaker, connection pool, mock adapter
and real adapter SHALL each expose `add_bounding_box`, the mock with the
same validation and one box per part.

#### Scenario: Mock box
- **WHEN** the mock adds a box to its canned block and then another
- **THEN** the first reads 10 x 10 x 10 mm and the second is refused
