# tools/surfacing Specification

## Purpose
Defines the surfacing tools: curves in space, surfaces from sketches and
curves, surface edits (knit, fill, thicken, trim, untrim, extend, offset),
face edits and fillets, cutting with a surface, mirroring surfaces, and
reading surface geometry (surface bodies, edges, sketch pictures).

## Requirements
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

### Requirement: Sweeps take guide curves and an orientation

`create_swept_surface` SHALL accept `guide_curves` (sketch or curve names),
`guide_edge_points_mm` (a point on each model edge used as a guide) and
`orientation` (`follow_path`, `keep_normal_constant`,
`follow_path_and_first_guide`, `follow_first_and_second_guide`; default
`follow_path`). The guide-based orientations SHALL be refused with an
invalid-input error when fewer guides than they need are given.

#### Scenario: A sweep guided by a model edge

- **WHEN** a profile line hangs from the end of a surface's edge, a path
  runs under that edge, and `create_swept_surface` gets the edge as a guide
  with `orientation: keep_normal_constant`
- **THEN** the new surface's top edge follows the guide edge

#### Scenario: A guide orientation without guides

- **WHEN** `orientation` is `follow_first_and_second_guide` and one guide
  is given
- **THEN** the tool returns an invalid-input error and builds nothing

### Requirement: Surface fillets take a profile

`add_surface_fillet` SHALL accept `profile` (`circular`,
`curvature_continuous`, `conic_rho`; default `circular`) and, for
`conic_rho`, `rho` between 0 and 1 exclusive. When a face fillet builds
nothing and its face sets lie on different bodies, the error SHALL say so
and suggest knitting them and filleting the shared edge.

#### Scenario: A curvature-continuous edge fillet

- **WHEN** two knitted surfaces share an edge and `add_surface_fillet` gets
  that edge with `profile: curvature_continuous` and 3 mm
- **THEN** a Fillet feature is built whose definition reads back
  curvature continuous

### Requirement: Surface bodies can be mirrored

`mirror_surface` SHALL mirror one or more surface bodies about a named
plane. With `knit` (default true) the copy SHALL be knitted to the
original, so a half shell mirrored on its open seam becomes one body.

#### Scenario: Mirror a half shell

- **WHEN** a surface body has an open edge on the Front plane and
  `mirror_surface` mirrors it about the Front plane
- **THEN** one surface body remains, with twice the area

### Requirement: Edges can be listed with their geometry

`list_edges` SHALL be read-only and describe every edge of the active
part's solid and surface bodies, or of one named body. Each edge SHALL
carry `index`, `body`, `body_kind`, `curve` (`line`, `circle`, `other`),
`start_mm`, `mid_mm`, `end_mm`, `length_mm` (the true length) and `open`
(true when one face uses it). `samples` (0-200) SHALL add that many points
along each edge; `open_only` SHALL keep only open edges.

#### Scenario: The open edges of a planar surface

- **WHEN** a part holds one 100 x 50 mm planar surface and `list_edges` is
  called with `open_only: true`
- **THEN** four edges are returned, all open, with lengths 100, 50, 100
  and 50 mm

### Requirement: A sketch picture's outline can be traced

`trace_sketch_picture` SHALL be read-only. Given a sketch holding a
picture, it SHALL return the picture's size and pixel size and the
outline of its ink pixels seen from `side` (`bottom`, `top`, `left`,
`right`), as points in sketch mm and in part mm. `threshold`, `pixel_box`
and `max_points` SHALL control what counts as ink, where to look and how
many points come back.

#### Scenario: No picture

- **WHEN** the named sketch holds no picture
- **THEN** the tool returns an error that says so

### Requirement: Ruled surfaces from model edges

`create_ruled_surface` SHALL build a ruled surface from model edges picked
by a point on each (`edge_points_mm`), with `type` one of
`tangent_to_surface`, `normal_to_surface`, `tapered_to_vector`,
`perpendicular_to_vector`, `sweep`, and a `distance_mm` greater than 0.
`tapered_to_vector` and `perpendicular_to_vector` SHALL take a
`reference_plane`; `tapered_to_vector` SHALL also take `angle_deg` and a
`flip` that puts the surface on the other side of the edge. The built
surface SHALL have the requested angle and distance, read back from the
feature's definition.

#### Scenario: A tapered surface around a rim

- **WHEN** `create_ruled_surface` gets the closed rim edge of the Part-C1001
  cockpit coaming, `tapered_to_vector` from the Top Plane, 30° and 70 mm,
  on the outward, downward side
- **THEN** the new surface's far edge lies 70 mm away along lines 30° from
  the plane's normal, and trimming it at the hull leaves 102,330 to
  102,340 mm²

#### Scenario: Tapered without a reference plane

- **WHEN** `type` is `tapered_to_vector` and no `reference_plane` is given
- **THEN** the tool returns an invalid-input error and builds nothing

### Requirement: Holes in surface bodies can be deleted

`delete_hole` SHALL close the holes of a surface body picked by a point on
an edge of each hole's loop, extending the body's own faces across each
hole, including a hole whose loop crosses a seam between two faces. The
body SHALL keep its face count.

#### Scenario: Slots that cross a face seam

- **WHEN** `delete_hole` gets one edge point on each of the two slots in
  the Part-A1001 pad (each slot split by the pad's seam)
- **THEN** the pad becomes two faces totalling 333.78 mm² with no open
  edges inside its outline

### Requirement: Cavity volume below a level

`measure_cavity_volume` SHALL report, for the active part's shelled solid,
the volume of its inside below a horizontal level (`level_mm` along an
axis, default y) and above it up to the closed top, as `below_mm3`,
`above_mm3` and `total_mm3`. It SHALL leave the part unchanged.

#### Scenario: The water bottle fill line

- **WHEN** Part-H1001 has `B@Sketch1` set to 67 and `measure_cavity_volume`
  gets the MAX level
- **THEN** `below_mm3` is 567,914.93 (± 1) and `above_mm3` is 85,499.85
  (± 1)

### Requirement: Boundary surface curves take model edges; end conditions are refused

`create_boundary_surface` SHALL accept, for each curve, a sketch or curve
name, or a model edge as a point on it (`[x, y, z]` mm), in order. It SHALL
accept `end_conditions` (`none`, `direction_vector`, `normal_to_profile`,
`tangency_to_face`, `curvature_to_face`), and SHALL refuse any value other
than `none` with an error that says the condition must be set in the
SOLIDWORKS GUI, building nothing (design.md D1: the API ignores or refuses
these settings on API-built features).

#### Scenario: An edge and a sketch arc

- **WHEN** the Part-J1001v2 handle hole is cut (Q13) and
  `create_boundary_surface` gets the hole's top edge as a point and the
  R65 arc's sketch
- **THEN** a Boundary-Surface feature is built between them (2,386.45 mm²
  with no end conditions)

#### Scenario: Curvature to face is asked for

- **WHEN** `end_conditions` includes `curvature_to_face`
- **THEN** the tool returns an error naming the condition and saying to
  set it in SOLIDWORKS, and builds nothing

### Requirement: Fill options the API cannot set are refused

`create_filled_surface` SHALL accept `curvature_control` (`contact`,
`tangent`, `curvature`; default `contact`) and `optimize_surface` (default
false), and SHALL refuse anything other than `contact` without optimize with
an error that says to set it in the SOLIDWORKS GUI, building nothing
(design.md D5: the API ignores these options, and changing them afterwards
loses the fill's body).

#### Scenario: A contact fill of the handle hole

- **WHEN** `create_filled_surface` closes the Part-J1001v2 handle hole (its
  four trimmed edges) with the defaults
- **THEN** one Surface-Fill feature of 8,396.46 mm² is built

#### Scenario: Optimize is asked for

- **WHEN** `optimize_surface` is true
- **THEN** the tool returns an error saying it cannot be set through the
  API, and builds nothing

### Requirement: Solid sweeps take guide curves

`create_sweep` SHALL accept `guide_curves`, `guide_edge_points_mm` and
`orientation` with the same meanings and checks as `create_swept_surface`.

#### Scenario: The cabinet handle

- **WHEN** Part-D1001's 10 x 15 ellipse is swept along Sketch2 with the
  projection of Sketch3 onto Sketch2 as a guide
- **THEN** the handle is ±23 mm wide and 10 mm thick at its centre, and the
  part with Chrome Stainless Steel weighs 458.00 g (± 0.5)
