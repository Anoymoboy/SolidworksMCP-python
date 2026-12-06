# tools/intersection-curve Specification

## Purpose
Lets an agent sketch where the sketch plane cuts the model.

## Requirements
### Requirement: Intersection curves are added to the open sketch
The server SHALL register `sketch_intersection_curve` (`face_points_mm`).
It SHALL add the curves where the open sketch's plane cuts the faces
through the points and reply with the sketch read back. No points, a bad
point, a point on no face, a plane that cuts none of the faces and no open
sketch SHALL be errors.

#### Scenario: A plate cut by the Right Plane
- **WHEN** a sketch on the Right Plane intersects a centred 60 x 40 x 10 mm
  plate's top, bottom and long side faces
- **THEN** four lines are added, 40, 40, 10 and 10 mm

### Requirement: Every adapter layer exposes sketch_intersection_curve
The base adapter interface, circuit breaker, connection pool, mock adapter
and real adapter SHALL each expose `sketch_intersection_curve`, the mock
with the same names and errors.

#### Scenario: Mock curves
- **WHEN** the mock intersects two faces
- **THEN** two lines are added
