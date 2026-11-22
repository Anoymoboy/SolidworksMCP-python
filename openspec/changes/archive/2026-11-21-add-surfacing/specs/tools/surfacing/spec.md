# Spec Delta

## ADDED Requirements

### Requirement: Splines and curves can be drawn in space

`add_spline` SHALL accept points with an optional `z` (mm) and a
`closed` flag. In a 3D sketch the spline SHALL pass through the points
as given; in a 2D sketch `z` SHALL be ignored, as before.
`create_curve_through_points` SHALL build a curve through two or more
`[x, y, z]` points (mm). `create_projected_curve` SHALL project one
sketch onto another sketch, or a sketch onto faces picked by points.
`create_composite_curve` SHALL join connected sketches, sketch segments
or edges into one curve. `create_helix` SHALL build a helix on a
circle sketch from two of height, pitch and revolutions. Each SHALL
return the new feature's name.

#### Scenario: A spline in a 3D sketch

- **WHEN** a 3D sketch is open and `add_spline` gets (0,0,0), (25,10,0),
  (50,0,20)
- **THEN** the sketch holds one spline whose end is at (50, 0, 20) mm

#### Scenario: A curve through points

- **WHEN** `create_curve_through_points` gets four points
- **THEN** the tree gains a `CurveInFile` feature and the payload names it

#### Scenario: Too few points

- **WHEN** a curve or spline gets one point
- **THEN** the tool returns an invalid-input error and builds nothing

### Requirement: Surfaces can be built from sketches and curves

`create_extruded_surface`, `create_revolved_surface`,
`create_planar_surface`, `create_swept_surface`,
`create_lofted_surface` and `create_boundary_surface` SHALL each build
one surface feature from named sketches or curves and return its name
and the new surface body's area (mm²). An extruded surface SHALL take a
depth, an optional second direction or mid plane, and end caps. A
revolved surface SHALL take an angle (default 360°). A planar surface
SHALL take a closed sketch. A swept surface SHALL take a profile and a
path. A lofted surface SHALL take two or more profiles and optional
guide curves. A boundary surface SHALL take direction-1 curves and
optional direction-2 curves.

#### Scenario: An extruded arc

- **WHEN** an open arc of radius 40 mm is extruded as a surface 50 mm
- **THEN** one surface body exists with area 6283.19 mm² (± 0.1)

#### Scenario: A planar surface needs a closed sketch

- **WHEN** `create_planar_surface` is given a sketch holding one open line
- **THEN** the tool returns an error saying the sketch must be closed,
  and builds nothing

#### Scenario: A boundary between two splines

- **WHEN** a boundary surface is built between two 3D splines
- **THEN** the payload names `Boundary-Surface1` and gives its area

### Requirement: Surface bodies can be listed

`list_surface_bodies` SHALL return each surface body's name, face count,
area (mm²), open-edge count and whether it is closed. `list_faces` SHALL
include faces of surface bodies, each tagged with its body and kind
(`solid` or `surface`).

#### Scenario: An open box

- **WHEN** a part holds a box of five knitted faces
- **THEN** `list_surface_bodies` reports one body, 5 faces, 4 open edges,
  not closed

### Requirement: Surfaces can be knit, filled and thickened

`knit_surfaces` SHALL knit named surface bodies, optionally into a
solid when they close a volume. `create_filled_surface` SHALL patch a
boundary given by points on its edges. `thicken_surface` SHALL thicken
a named surface body by a thickness on side 1, side 2 or both, or fill
a closed body's volume, and report the solid's volume.

#### Scenario: A closed box knits into a solid

- **WHEN** six faces of a 20 mm cube are knitted with `create_solid`
- **THEN** a solid of 8000 mm³ exists and no surface body remains

#### Scenario: Thicken outward

- **WHEN** the r 40 extruded arc surface is thickened 2 mm on side 1
- **THEN** the solid's volume is 12880.53 mm³ (± 1)

### Requirement: Surfaces can be trimmed, untrimmed, extended and offset

`trim_surface` SHALL trim with a named tool surface (standard) or trim
named surfaces against each other (mutual), keeping or removing the
pieces picked by points. `untrim_surface` SHALL untrim a face picked by
a point (all, internal or external edges). `extend_surface` SHALL extend
edges or a face, picked by points, by a distance, linearly or along the
surface's shape. `offset_surface` SHALL offset faces by a distance.

#### Scenario: Keep one half

- **WHEN** a 100 mm square is trimmed by a wall through x = 0, keeping
  the piece at x = 25
- **THEN** the trimmed body spans x 0..50 with area 5000 mm²

#### Scenario: A pick off the surface

- **WHEN** a trim pick point lies on no surface
- **THEN** the tool returns an invalid-input error naming the point

#### Scenario: Extend one edge

- **WHEN** one 30 mm edge of a 40 × 30 planar surface is extended 10 mm
- **THEN** the area is 1500 mm²

### Requirement: Faces can be moved, deleted and filleted

`move_face` SHALL offset, translate or rotate faces picked by points on
a solid or surface body. `delete_face` SHALL delete faces, delete and
patch, or delete and fill. `add_surface_fillet` SHALL fillet edges of a
surface body by a radius, or build a face fillet between two face sets.
`cut_with_surface` SHALL cut solids with a named surface, keeping a
chosen side.

#### Scenario: Offset the top face

- **WHEN** the top face of a 40 × 30 × 20 block is offset 5 mm
- **THEN** the volume is 30000 mm³

#### Scenario: Delete a block's top

- **WHEN** the top face of the block is deleted without patching
- **THEN** the part holds one surface body of 5 faces and no solid

### Requirement: Results are measured, not trusted

Each surfacing tool SHALL check that its feature appeared in the tree
and that the bodies changed, and SHALL report an error naming the
selection it used when nothing was built, even if SOLIDWORKS reported
success.

#### Scenario: Nothing built

- **WHEN** SOLIDWORKS returns without adding a feature
- **THEN** the tool returns `status: "error"` and the part is unchanged
