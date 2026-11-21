# Surfacing Tools

Build surface bodies and the curves they hang on: splines and 3D curves in space, then extruded, revolved, planar, swept, lofted and boundary surfaces. Each tool reports the feature it built and the new surface body's area, measured after the build, and `list_surface_bodies` shows every surface body's area and open edges.

> **Prerequisite:** An active Part document. Inputs are in millimetres and degrees.

**Total tools in this category: 11**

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

Sweep a profile along a path as a surface. The profile may be open; the path is a sketch, a helix or a curve, and the profile must meet it at its start.

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `profile` | string | ✅ | The profile sketch |
| `path` | string | ✅ | The path |

---

### `create_lofted_surface`

Loft a surface through profiles in order.

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `profiles` | list of strings | ✅ | | Two or more profiles, in order |
| `guide_curves` | list of strings | | | Guide curves |
| `closed` | bool | | false | Close back to the first profile |

---

### `create_boundary_surface`

Build a boundary surface between curves in one or two directions (two curves in all, at least).

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `direction1` | list of strings | ✅ | Curves in direction 1, in order |
| `direction2` | list of strings | | Curves that cross them, in order |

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

### `list_surface_bodies`

List the active part's surface bodies. Read-only.

**Returns:** `surface_bodies` (each `name`, `face_count`, `area_mm2`, `edge_count`, `open_edge_count`, `closed`), `count`, `total_area_mm2`, `solid_bodies` (each `name`, `volume_mm3`). A body with no open edges is closed and can be knit or thickened into a solid.
