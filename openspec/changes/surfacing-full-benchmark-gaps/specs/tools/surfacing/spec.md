# Spec Delta

## ADDED Requirements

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
