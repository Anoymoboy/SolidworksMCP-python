# Surfacing Tools

Build surface bodies and the curves they hang on: splines and 3D curves in space, then extruded, revolved, planar, swept, lofted and boundary surfaces; knit, fill, trim, untrim, extend and offset them, and thicken or knit them into solids; move, delete and fillet faces, cut solids with a surface, and mirror surface bodies. `list_edges` reads every edge's ends and length, and `trace_sketch_picture` turns a sketch picture's outline into points. Boundary bosses and cuts report the change in solid volume. Surface builders report new surface areas, and `list_surface_bodies` shows every surface body's area and open edges.

> **Prerequisite:** An active Part document. Inputs are in millimetres and degrees.

**Total tools in this category: 31**

A typical order: `create_sketch` or `create_3d_sketch` → `add_spline` / `add_line` / `add_arc` → `exit_sketch` → a surface tool → `list_surface_bodies`.

Sketches and curves are named as the feature tree shows them (`Sketch1`, `3DSketch2`, `Curve1`, `Helix/Spiral1`). Sketches for surfaces may be open. Edges and faces are picked by a point on them in mm (within 0.01 mm); `list_faces` reports face points.

Splines in space use the sketching tool `add_spline` in a 3D sketch: give each point a `z`, and `closed: true` to join the end to the start.

---

### `create_extruded_surface`

Extrude a sketch as a surface.

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `sketch_name` | string | ✅ | | The sketch |
| `depth_mm` | number | ✅ | | Depth (the total when `mid_plane`) |
| `end_condition` | `blind` \| `mid_plane` | | `blind` | One way, or split about the sketch plane |
| `reverse` | bool | | false | Extrude the other way |
| `depth2_mm` | number | | | Also extrude this far the other way (blind only) |
| `cap_ends` | bool | | false | Close the ends (a closed sketch only) |

**Returns:** `feature`, `feature_type`, `new_surface_bodies` (each `name`, `face_count`, `area_mm2`, `edge_count`, `open_edge_count`, `closed`), `surface_bodies`, `solid_bodies`. Every surface tool returns this shape.

---

### `create_revolved_surface`

Revolve a sketch about its centerline (`add_centerline`) as a surface.

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `sketch_name` | string | ✅ | | The sketch, with a centerline |
| `angle_deg` | number | | 360 | Revolve angle |
| `reverse` | bool | | false | Revolve the other way |
| `mid_plane` | bool | | false | Split the angle about the sketch plane |

---

### `create_planar_surface`

Fill a closed flat sketch, or a closed flat loop of model edges, with a planar surface. Give one of:

| Parameter | Type | Description |
|-----------|------|-------------|
| `sketch_name` | string | A closed sketch |
| `edge_points_mm` | list of `[x, y, z]` | A point on each edge of the loop |

---

### `create_swept_surface`

Sweep a profile along a path as a surface. The profile may be open; the path is a sketch, a helix or a curve, and the profile must meet it at its start. Guides steer the profile's ends: sketches or curves, or model edges picked by a point.

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `profile` | string | ✅ | | The profile sketch |
| `path` | string | ✅ | | The path |
| `guide_curves` | list of strings | | | Guide sketches or curves |
| `guide_edge_points_mm` | list of `[x, y, z]` | | | A point on each model edge used as a guide |
| `orientation` | `follow_path` \| `keep_normal_constant` \| `follow_path_and_first_guide` \| `follow_first_and_second_guide` | | `follow_path` | How the profile turns; `keep_normal_constant` keeps it parallel to its own plane |

A side wall hanging from a surface's edge: profile a line from the edge's end down to the floor, path along the floor, the edge as a guide, `keep_normal_constant`. Draw a one-line profile in a 2D sketch on a plane (a reference plane if needed): in a 3D sketch a lone line leaves the profile's plane undefined and the sweep can stop short.

---

### `create_lofted_surface`

Loft a surface through profiles in order.

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `profiles` | list of strings | ✅ | | Two or more profiles, in order |
| `guide_curves` | list of strings | | | Guide curves |
| `closed` | bool | | false | Close back to the first profile |

---

### `create_boundary_boss`

Add solid material between ordered profiles. For a cylinder, draw equal circles on parallel planes and pass their sketch names in `direction1`.

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `direction1` | list of names or `[x, y, z]` | Yes | At least one curve in order |
| `direction2` | list of names or `[x, y, z]` | No | Crossing curves in order |

Supply at least two curves in total. Use sketch or curve names, or points on model edges in mm. The result includes `feature`, `feature_type`, `solid_bodies` with each body's name and `volume_mm3`, and `volume_change_mm3` (total after minus total before).

---

### `create_boundary_cut`

Remove material between profiles that intersect an existing solid. Use the same `direction1` and optional `direction2` inputs as [the boss](#create_boundary_boss). The result has the same fields. A cut reports a negative `volume_change_mm3`. Both tools report an error if the total solid volume stays the same.

---

### `create_boundary_surface`

Build a boundary surface between curves in one or two directions (two curves in all, at least). A curve is a sketch or curve name, or a model edge given as a point on it. Put a lone sketch curve in a sketch of its own.

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `direction1` | list of names or `[x, y, z]` | ✅ | Curves in direction 1, in order |
| `direction2` | list of names or `[x, y, z]` | | Curves that cross them, in order |
| `end_conditions` | list of `none`, `direction_vector`, `normal_to_profile`, `tangency_to_face`, `curvature_to_face` | | Only `none` is built |

End conditions (tangency or curvature to a face, a draft from a direction vector, tangent lengths) cannot be set through the SOLIDWORKS API: it ignores them on features it did not build in its own window. Asking for one is an error. Build the surface, then edit the Boundary-Surface feature in SOLIDWORKS to set them.

---

### `create_curve_through_points`

Build a Curve Through XYZ Points.

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `points_mm` | list of `[x, y, z]` | ✅ | | Two or more points |
| `closed` | bool | | false | Join the last point to the first (3+ points) |

**Returns:** `feature` (e.g. `Curve1`), `feature_type` (`CurveInFile`).

---

### `create_projected_curve`

Project a sketch onto another sketch (two sketches on crossing planes) or onto faces.

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `sketch_name` | string | ✅ | The sketch to project |
| `onto_sketch` | string | one of | Sketch on sketch |
| `face_points_mm` | list of `[x, y, z]` | one of | Sketch on faces: a point on each face |
| `reverse` | bool | | Project the other way |

---

### `create_composite_curve`

Join connected sketch segments and model edges into one curve. The pieces must meet end to end.

| Parameter | Type | Description |
|-----------|------|-------------|
| `sketch_names` | list of strings | Sketches whose segments join the curve |
| `edge_points_mm` | list of `[x, y, z]` | A point on each model edge |

---

### `create_helix`

Build a helix on a sketch holding one circle. Give the two sizes `defined_by` names; the third is worked out and returned.

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `sketch_name` | string | ✅ | | The circle's sketch |
| `defined_by` | `pitch_and_revolutions` \| `height_and_revolutions` \| `height_and_pitch` | | `pitch_and_revolutions` | Which two sizes are given |
| `height_mm`, `pitch_mm`, `revolutions` | number | two of | | The sizes |
| `clockwise` | bool | | false | Turn clockwise |
| `reverse` | bool | | false | Grow the other way |
| `start_angle_deg` | number | | 0 | Where on the circle it starts |

**Returns:** `feature`, `feature_type`, `height_mm`, `pitch_mm`, `revolutions`.

---

### `knit_surfaces`

Knit surface bodies that share edges into one body, or into a solid when they close a volume.

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `surface_names` | list of strings | ✅ | | Two or more surface bodies |
| `create_solid` | bool | | false | Make a solid (the set must close with no gaps) |
| `merge_entities` | bool | | true | Merge faces on one surface |
| `gap_tolerance_mm` | number | | 0.0025 | Largest gap knitted closed |

A solid shows up in `solid_bodies` with its `volume_mm3`; the surfaces are absorbed.

---

### `create_filled_surface`

Patch a closed loop of edges, picked by a point on each.

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `edge_points_mm` | list of `[x, y, z]` | ✅ | | A point on each edge of the loop |
| `curvature_control` | `contact` \| `tangent` \| `curvature` | | `contact` | Only `contact` is built |
| `optimize_surface` | bool | | false | Must stay false |

Tangent or curvature control and optimize surface cannot be set through the SOLIDWORKS API: `InsertFillSurface2` ignores them, and changing them on the feature afterwards loses its body. Asking for one is an error; set them by editing the Surface-Fill feature in SOLIDWORKS.

---

### `thicken_surface`

Thicken a surface body into a solid, or fill the volume a closed surface body encloses.

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `surface_name` | string | ✅ | | The surface body |
| `thickness_mm` | number | unless `fill_volume` | 0 | Thickness |
| `side` | `side1` \| `side2` \| `both` | | `side1` | Where the material goes |
| `fill_volume` | bool | | false | Fill a closed body's volume |
| `merge_result` | bool | | true | Merge with touching solids |

---

### `trim_surface`

Trim surfaces where they cross, keeping (or removing) the pieces picked by a point on each.

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `pieces_mm` | list of `[x, y, z]` | ✅ | | A point on each piece |
| `trim_tool` | string | one of | | Standard trim: a surface body, plane or sketch |
| `mutual_surfaces` | list of strings | one of | | Mutual trim: two or more surface bodies |
| `keep_pieces` | bool | | true | False removes the picked pieces |

The server turns the view to face each piece before it picks it, as SolidWorks picks pieces on screen. A point off every face is an `invalid_input` error naming the nearest distance.

---

### `untrim_surface`

Untrim a surface face: `internal` closes its holes; `external` or `all` grow its outer edges by `distance_pct` of its natural size (0 leaves them).

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `face_point_mm` | `[x, y, z]` | ✅ | | A point on the face |
| `edges` | `all` \| `internal` \| `external` | | `all` | Which edges |
| `distance_pct` | number 0-100 | | 0 | How far outer edges grow |
| `merge_result` | bool | | true | Replace the original surface |

---

### `extend_surface`

Extend edges of a surface by a distance: the edges picked by points, or every edge of a face.

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `distance_mm` | number | ✅ | | How far |
| `edge_points_mm` | list of `[x, y, z]` | one of | | A point on each edge |
| `face_point_mm` | `[x, y, z]` | one of | | A point on a face: all its edges |
| `extend_type` | `same_surface` \| `linear` | | `same_surface` | Follow the surface, or go straight |

---

### `offset_surface`

Offset faces of a solid or surface into a new surface body; 0 copies them.

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `face_points_mm` | list of `[x, y, z]` | ✅ | | A point on each face |
| `distance_mm` | number | ✅ | | Offset (0 or more) |
| `reverse` | bool | | false | The other side |

---

### `move_face`

Offset, translate or rotate faces of a solid or surface; neighbour faces stretch to follow.

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `face_points_mm` | list of `[x, y, z]` | ✅ | | A point on each face |
| `move_type` | `offset` \| `translate` \| `rotate` | | `offset` | How to move |
| `distance_mm` | number | offset | | Along the normal; negative moves into the body |
| `translate_mm` | `[dx, dy, dz]` | translate | | The move |
| `origin_mm` | `[x, y, z]` | rotate | | The point to turn about |
| `angles_deg` | `[about x, about y, about z]` | rotate | | The turn |

---

### `delete_face`

Delete faces. `delete` leaves an open surface body; `delete_and_patch` extends the neighbouring faces to close the gap (it removes a fillet and gives back the sharp corner); `delete_and_fill` fills the gap.

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `face_points_mm` | list of `[x, y, z]` | ✅ | | A point on each face |
| `mode` | `delete` \| `delete_and_patch` \| `delete_and_fill` | | `delete` | What happens to the gap |

---

### `add_surface_fillet`

Fillet surfaces: a constant radius on edges of one surface body, or a face fillet between two face sets (it trims and joins them). For edges of a solid use [`add_fillet`](modeling.md).

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `radius_mm` | number | ✅ | Radius |
| `edge_points_mm` | list of `[x, y, z]` | one of | Edges of a surface body |
| `face1_points_mm`, `face2_points_mm` | lists of `[x, y, z]` | one of | The two face sets |
| `side_point_mm` | `[x, y, z]` | | A point in the corner where the fillet goes (face fillet) |
| `profile` | `circular` \| `curvature_continuous` \| `conic_rho` | | Cross-section; default `circular` |
| `rho` | number | | Conic rho, 0 to 1 exclusive (`conic_rho` only) |

Without `side_point_mm` SOLIDWORKS picks the corner. With it the server tries each side and keeps the one whose round passes nearest the point. If a face fillet between two separate surfaces builds nothing, knit them with `knit_surfaces` and fillet the shared edge with `edge_points_mm`.

---

### `cut_with_surface`

Cut the part's solid bodies with a surface body or plane that crosses them.

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `surface_name` | string | ✅ | | Surface body or plane |
| `flip` | bool | | false | Keep the other side |

---

### `list_surface_bodies`

List the active part's surface bodies. Read-only.

**Returns:** `surface_bodies` (each `name`, `face_count`, `area_mm2`, `edge_count`, `open_edge_count`, `closed`), `count`, `total_area_mm2`, `solid_bodies` (each `name`, `volume_mm3`). A body with no open edges is closed and can be knit or thickened into a solid.

---

### `list_edges`

List the edges of the part's solid and surface bodies with their geometry. Read-only.

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `body` | string | | | Only this body |
| `open_only` | bool | | false | Only edges used by one face |
| `samples` | integer | | 0 | Points along each edge (up to 200) |
| `limit` | integer | | 200 | Most edges returned |

**Returns:** `edges` (each `index`, `body`, `body_kind` (`solid` or `surface`), `curve` (`line`, `circle`, `other`), `start_mm`, `mid_mm`, `end_mm`, `length_mm` (the true length), `open`, and `samples_mm` with `samples`), `edge_count`, `returned`, `truncated`.

---

### `mirror_surface`

Mirror surface bodies about a plane. With `knit` the copy joins the original into one body, so a half shell mirrored on its open seam becomes whole.

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `surface_names` | list of strings | ✅ | | Surface bodies to mirror |
| `mirror_plane` | string | ✅ | | Plane, e.g. `Front Plane` |
| `knit` | bool | | true | Knit the copy to the original |

---

### `trace_sketch_picture`

Trace the outline of a sketch picture's dark pixels into points, in the sketch's mm and in part mm. Read-only. Pass `points_sketch_mm` to `add_spline` in a sketch on the same plane.

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `sketch_name` | string | ✅ | | The sketch holding the picture |
| `side` | `bottom` \| `top` \| `left` \| `right` | | `bottom` | Which outline: `bottom` is each pixel column's lowest dark pixel |
| `threshold` | integer | | 600 | A pixel is ink when R+G+B is below this (of 765) |
| `pixel_box` | `[col0, row0, col1, row1]` | | | Only look here (row 0 at the top) |
| `max_points` | integer | | 60 | Most points returned |
| `picture_index` | integer | | 0 | Which picture in the sketch |

**Returns:** `pixels`, `size_mm`, `mm_per_pixel`, `pixel_points`, `points_sketch_mm`, `points_mm`, `count`. Check the ends against known geometry: a trace is accurate to about one pixel (`mm_per_pixel`).

---

### `get_sketch_geometry`

Read a sketch's plane and every segment. Read-only.

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `sketch_name` | string | ✅ | The sketch to read |

**Returns:** `plane` (`origin_mm`, `x_axis`, `y_axis`), `is_3d`, `fully_defined`, `segments` (each `index`, `kind` (`line`, `arc`, `ellipse`, `spline`, `other`), `construction`, `length_mm`, `start`/`end`; arcs add `center` and `radius_mm`, ellipses `center`, `major_point` and `minor_point`, splines `fit_points`; every point has `sketch_mm` and `part_mm`) and `count`.

---

### `create_ruled_surface`

A ruled surface from model edges (Insert > Surface > Ruled Surface), e.g. a flange tapered from a rim.

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `edge_points_mm` | list of `[x, y, z]` | ✅ | | A point on each edge |
| `ruled_type` | `tangent_to_surface` \| `normal_to_surface` \| `tapered_to_vector` \| `perpendicular_to_vector` \| `sweep` | ✅ | | How the surface leaves the edges |
| `distance_mm` | number | ✅ | | How far it runs |
| `reference_plane` | string | | | The vector's plane (tapered and perpendicular) |
| `angle_deg` | number | | 0 | Tapered: angle to the plane's normal (0 to 180) |
| `flip` | bool | | false | The other side of the edge |

Check which way it went with `list_edges` on the new body: the far edge should lie where you expect.

---

### `delete_hole`

Close holes in a surface body so no trace is left; the body's faces grow across each hole, also across a seam between faces (`untrim_surface` cannot).

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `edge_points_mm` | list of `[x, y, z]` | ✅ | A point on one edge of each hole |

---

### `measure_cavity_volume`

The inside of a shelled part below and above a level, e.g. fluid up to a fill line. Read-only; the Shell is suppressed for the measurement and restored.

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `level_mm` | number | ✅ | | The level, along `axis` |
| `axis` | `x` \| `y` \| `z` | | `y` | The part axis that points up |

**Returns:** `below_mm3`, `above_mm3`, `total_mm3`, `level_mm`, `axis`, `shell_feature`. The part needs exactly one Shell feature. For mass, multiply `below_mm3` by the density (water: 0.001 g/mm³).
