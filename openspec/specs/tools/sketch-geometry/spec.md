# tools/sketch-geometry Specification

## Purpose
Lets an agent read a sketch's plane and segments, and draw ellipses and arcs with a set orientation and direction, so curves can be rebuilt from a given sketch.

## Requirements
### Requirement: A sketch's geometry can be read

`get_sketch_geometry` SHALL report a named sketch's plane (origin and axes
in part mm), whether it is 3D, whether it is fully defined, and each
segment: index, kind (`line`, `arc`, `ellipse`, `spline`, other),
construction flag, length, start and end, and by kind the centre and
radius, the ellipse centre with major and minor axis ends, or the spline's
fit points. Points SHALL be given in sketch mm and part mm. It SHALL be
read-only.

#### Scenario: The paddle board guide sketches

- **WHEN** `get_sketch_geometry` reads Part-B1001v2's Sketch CCC
- **THEN** it reports one ellipse centred at (0, 40, 1600) part mm with its
  major axis end 45 mm along x and its minor axis end 20 mm along y

#### Scenario: Construction lines are marked

- **WHEN** it reads Part-D1001's Sketch3
- **THEN** the centre lines are `construction: true` and the width guide's
  line and spline are `construction: false`

### Requirement: Ellipses can be oriented

`add_ellipse` SHALL accept `angle_deg`, the major axis's angle from the
sketch x axis (default 0).

#### Scenario: Long axis along y

- **WHEN** `add_ellipse` gets major 15, minor 10 and `angle_deg` 90
- **THEN** the ellipse's major axis end lies 7.5 mm from the centre along
  the sketch y axis

### Requirement: Arcs choose their direction

`add_arc` SHALL accept `direction` (`counterclockwise` default,
`clockwise`), giving which way the arc runs from start to end around its
centre.

#### Scenario: The short way round

- **WHEN** `add_arc` gets centre (0, 0), start (10, 0), end (0, 10) and
  `direction: clockwise`
- **THEN** the arc is 270° long
