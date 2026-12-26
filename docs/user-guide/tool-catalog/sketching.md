# Sketching Tools

Build 2-D sketch geometry (lines, circles, arcs, splines, polygons) and apply geometric constraints and driven dimensions. Sketches are the prerequisite for every extrusion, revolve, sweep, and loft feature.

> **Prerequisite:** An active part document with an active sketch edit session.

**Total tools in this category: 29**

---

### `fully_define_sketch`

Add missing relations and dimensions to the open sketch. Give `sketch_name` to
edit a closed sketch first. Close any other sketch before doing so. The target
stays open for inspection.

Both `relations` and `dimensions` default to true. Set either to false to skip it.
The only supported `datum` is `"origin"`. Baseline dimensions appear below
and to the left of the sketch.

The result's `data` contains `state_before`, `state_after`, `relations_added`
and `dimensions_added`. A partial pass can leave the sketch `under_defined`.
Check for `fully_defined` before leaving the sketch. An over-defined result
is an error. Inspect the sketch for conflicting constraints.

---

### `check_sketch_fully_defined`

Check whether a sketch is fully defined, under-defined or over-defined.

Use it after adding relations and dimensions, to see if the sketch still has free geometry.

**Prerequisite:** Active part with a sketch

**Parameters:**

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `sketch_name` | `str?` | — | `None` | Optional sketch name. If omitted, checks the active or last sketch. |

**Sample call:**

```json
{
  "sketch_name": "Sketch1"
}
```

---

### `create_sketch`

Open a new sketch on a plane of the active part, ready for lines, circles and other sketch entities.

**Prerequisite:** Active part document, no active sketch

**Parameters:**

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `plane` | `str` | ✅ | `` | Sketch plane name (e.g., 'Top', 'Front', 'Right', 'XY', 'XZ', 'YZ') |
| `sketch_name` | `str?` | — | `None` | Sketch name alias |

**Sample call:**

```json
{
  "plane": "Front"
}
```

---

### `add_line`

Draw a straight line between two points in the open sketch, in mm.

**Prerequisite:** Active sketch edit mode

**Parameters:**

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `x1` | `float?` | — | `None` | Start point X coordinate in mm |
| `y1` | `float?` | — | `None` | Start point Y coordinate in mm |
| `x2` | `float?` | — | `None` | End point X coordinate in mm |
| `y2` | `float?` | — | `None` | End point Y coordinate in mm |
| `start_x` | `float?` | — | `None` | Start point X alias |
| `start_y` | `float?` | — | `None` | Start point Y alias |
| `end_x` | `float?` | — | `None` | End point X alias |
| `end_y` | `float?` | — | `None` | End point Y alias |
| `construction` | `bool` | — | `False` | Construction geometry flag |

**Sample call:**

```json
{
  "x1": 0.0,
  "y1": 0.0,
  "x2": 80.0,
  "y2": 0.0
}
```

---

### `add_circle`

Draw a circle in the open sketch from its centre and radius, in mm.

**Prerequisite:** Active sketch edit mode

**Parameters:**

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `center_x` | `float` | ✅ | `` | Circle center X coordinate in mm |
| `center_y` | `float` | ✅ | `` | Circle center Y coordinate in mm |
| `radius` | `float` | ✅ | `` | Circle radius in mm |
| `construction` | `bool` | — | `False` | Construction geometry flag |

**Sample call:**

```json
{
  "center_x": 0.0,
  "center_y": 0.0,
  "radius": 15.0
}
```

---

### `add_rectangle`

Draw a closed, axis-aligned rectangle in the open sketch from two opposite corners, in mm.

**Prerequisite:** Active sketch edit mode

**Parameters:**

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `x1` | `float?` | — | `None` | First corner X coordinate in mm |
| `y1` | `float?` | — | `None` | First corner Y coordinate in mm |
| `x2` | `float?` | — | `None` | Opposite corner X coordinate in mm |
| `y2` | `float?` | — | `None` | Opposite corner Y coordinate in mm |
| `corner1_x` | `float?` | — | `None` | Corner 1 X alias |
| `corner1_y` | `float?` | — | `None` | Corner 1 Y alias |
| `corner2_x` | `float?` | — | `None` | Corner 2 X alias |
| `corner2_y` | `float?` | — | `None` | Corner 2 Y alias |
| `construction` | `bool` | — | `False` | Construction geometry flag |

**Sample call:**

```json
{
  "x1": -40.0,
  "y1": 0.0,
  "x2": 40.0,
  "y2": 52.0
}
```

---

### `exit_sketch`

Close the open sketch so a feature can use it.

**Prerequisite:** Active sketch edit mode

**Sample call:**

```json
{}
```

---

### `add_arc`

Draw a circular arc in the open sketch from its centre, start point and end point, in mm.

**Prerequisite:** Active sketch edit mode

**Parameters:**

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `center_x` | `float` | ✅ | `` | Arc center X coordinate in mm |
| `center_y` | `float` | ✅ | `` | Arc center Y coordinate in mm |
| `start_x` | `float` | ✅ | `` | Arc start point X coordinate in mm |
| `start_y` | `float` | ✅ | `` | Arc start point Y coordinate in mm |
| `end_x` | `float` | ✅ | `` | Arc end point X coordinate in mm |
| `end_y` | `float` | ✅ | `` | Arc end point Y coordinate in mm |
| `direction` | `str` | | `counterclockwise` | `counterclockwise` or `clockwise`: which way the arc runs from start to end |

**Sample call:**

```json
{
  "center_x": 0.0,
  "center_y": 0.0,
  "start_x": -30.0,
  "start_y": 0.0,
  "end_x": 30.0,
  "end_y": 0.0
}
```

---

### `add_spline`

Draw a smooth spline through a list of points in the open 2D or 3D sketch, in mm. In a 3D sketch (`create_3d_sketch`) give each point a `z` to draw a curve in space, e.g. for a [boundary surface](surfacing.md#create_boundary_surface).

**Prerequisite:** Active sketch edit mode

**Parameters:**

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `points` | `List[Dict[str, float]]` | ✅ | `` | Points the spline passes through, each `x`, `y` (and `z` in a 3D sketch) in mm |
| `closed` | `bool` | | `false` | Close the spline back to its first point (3+ points) |

**Sample call:**

```json
{
  "points": [
    {
      "x": 0.0,
      "y": 0.0
    },
    {
      "x": 10.0,
      "y": 15.0
    },
    {
      "x": 20.0,
      "y": 10.0
    }
  ]
}
```

---

### `add_centerline`

Draw a centreline (construction line) in the open sketch, in mm.

**Prerequisite:** Active sketch edit mode

**Parameters:**

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `x1` | `float?` | — | `None` | Start point X coordinate in mm |
| `y1` | `float?` | — | `None` | Start point Y coordinate in mm |
| `x2` | `float?` | — | `None` | End point X coordinate in mm |
| `y2` | `float?` | — | `None` | End point Y coordinate in mm |
| `start_x` | `float?` | — | `None` | Start point X alias |
| `start_y` | `float?` | — | `None` | Start point Y alias |
| `end_x` | `float?` | — | `None` | End point X alias |
| `end_y` | `float?` | — | `None` | End point Y alias |
| `construction` | `bool` | — | `False` | Construction geometry flag |

**Sample call:**

```json
{
  "x1": 0.0,
  "y1": 0.0,
  "x2": 0.0,
  "y2": 120.0
}
```

---

### `add_polygon`

Draw a regular polygon (e.g. a hexagon) in the open sketch from its centre, radius and number of sides.

**Prerequisite:** Active sketch edit mode

**Sample call:**

```json
{}
```

---

### `add_parabola`

Draw a parabolic arc in the active 2D sketch. The axis runs from the apex through the focus.

**Prerequisite:** Active sketch edit mode

**Parameters:** Supply all four points in sketch coordinates in mm. Use finite numbers. The focus and apex must differ. The start and end must differ.

**Sample call:**

```json
{
  "focus_x": 0, "focus_y": 10,
  "apex_x": 0, "apex_y": 0,
  "start_x": -20, "start_y": 10,
  "end_x": 20, "end_y": 10
}
```

The `parabola` result includes the eight coordinates, the segment `id` and `length_mm`. This arc is about 45.912 mm long.

---

### `add_ellipse`

Draw an ellipse in the open sketch from its centre and axis lengths, in mm.

**Prerequisite:** Active sketch edit mode

**Parameters:** `center_x`, `center_y` (mm, default 0), `major_axis` (default 20), `minor_axis` (default 10), and `angle_deg` (default 0), the major axis's angle from the sketch x axis; 90 puts the long axis along y.

**Sample call:**

```json
{}
```

---

### `add_sketch_constraint`

Add a geometric relation between sketch entities: horizontal, vertical, parallel, perpendicular, tangent, coincident, concentric, equal, symmetric, collinear or fix.

**Prerequisite:** Active sketch edit mode with named entities

**SolidWorks automation note:** Implemented via `ISketchRelationManager.AddRelation(entities, swConstraintType_e)`. Entities must be IDs returned from a previous `add_line` / `add_circle` / `add_arc` call (e.g. `"Line_1"`).

**Parameters:**

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `entity1` | `str` | ✅ | `` | First entity name or ID |
| `entity2` | `str?` | — | `None` | Second entity name or ID (for two-entity relations) |
| `entity3` | `str?` | — | `None` | Third entity name or ID. **Required only for `symmetric`** (the centerline of symmetry, e.g. `"Centerline_5"`); must be `None` for all other relations |
| `relation_type` | `str` | ✅ | `` | One of the supported relation names (see below) |

**Supported `relation_type` values (case-insensitive):**

| Name | Entity arity | Notes |
|------|--------------|-------|
| `horizontal` | 1 or 2 | Line(s) horizontal; with 2 endpoints aligns them horizontally |
| `vertical` | 1 or 2 | Line(s) vertical; with 2 endpoints aligns them vertically |
| `parallel` | 2 | Two lines parallel |
| `perpendicular` | 2 | Two lines at 90° |
| `tangent` | 2 | Line ↔ arc/circle, or arc ↔ arc |
| `coincident` | 2 | Two points (or point on entity) share location |
| `concentric` | 2 | Two arcs/circles share center |
| `equal` | 2 | Equal length (lines) or equal radius (arcs/circles) — maps to `swConstraintType_SAMELENGTH` |
| `symmetric` | 3 | Two entities about a centerline; `entity3` must be the centerline ID returned by `add_centerline` |
| `collinear` | 2 | Two lines on the same infinite line |
| `fix` | 1 | Pin the entity in place |

> **`entity3` is only used by `symmetric`.** All other relation types reject a non-null `entity3` with a clear error.

**Sample call (two-entity perpendicular):**

```json
{
  "entity1": "Line_1",
  "entity2": "Line_2",
  "relation_type": "perpendicular"
}
```

**Sample call (three-entity symmetric):**

```json
{
  "entity1": "Line_1",
  "entity2": "Line_2",
  "entity3": "Centerline_5",
  "relation_type": "symmetric"
}
```

**Sample call (single-entity horizontal):**

```json
{
  "entity1": "Line_1",
  "relation_type": "horizontal"
}
```

**Response shape on success:**

```json
{
  "status": "success",
  "constraint": {
    "id": "Constraint_3",
    "type": "perpendicular",
    "entity1": "Line_1",
    "entity2": "Line_2"
  }
}
```

---

### `add_sketch_dimension`

Add a driving dimension to sketch entities: linear, angular, radial or diameter.

**Prerequisite:** Active sketch edit mode

**SolidWorks automation note:** In real SolidWorks sessions, sketch dimension creation can open the interactive `Modify` approval dialog and block unattended runs. The implementation keeps the sketch-input preferences disabled for the full automation session and uses `AddRadialDimension2` or `AddDiameterDimension2` for radial and diameter dimensions so these calls stay non-interactive.

**Parameters:**

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `entity1` | `str` | ✅ | `` | First entity name or ID |
| `entity2` | `str?` | — | `None` | Second entity name or ID (for distance dimensions) |
| `dimension_type` | `str` | — | `linear` | Dimension type (linear, radial, angular, etc.) |
| `value` | `float` | ✅ | `` | Dimension value in mm or degrees |

**Sample call:**

```json
{
  "entity1": "Line_1",
  "value": 50.0
}
```

**Why this is implemented this way:**

- SolidWorks may treat sketch dimension creation like an interactive Smart Dimension workflow unless the sketch-input preferences are suppressed.
- The adapter disables `swInputDimValOnCreate`, `swSketchAcceptNumericInput`, `swSketchCreateDimensionOnlyWhenEntered`, and `swScaleSketchOnFirstDimension` when automation connects, so the tool does not wait for a manual approve click.
- Radial and diameter dimensions use the dedicated `IModelDoc2` APIs instead of the generic extension call because that path is more reliable for circles and arcs in live COM sessions.

---

### `sketch_linear_pattern`

Repeat sketch entities in a straight line at a fixed spacing.

**Prerequisite:** Active sketch edit mode

**Sample call:**

```json
{}
```

---

### `sketch_circular_pattern`

Repeat sketch entities around the sketch origin, e.g. a bolt circle.

**Prerequisite:** Active sketch edit mode

**Sample call:**

```json
{}
```

---

### `sketch_mirror`

Mirror sketch entities about a centreline in the open sketch.

**Prerequisite:** Active sketch edit mode

**Sample call:**

```json
{}
```

---

### `sketch_offset`

Offset sketch entities by a distance in mm, outward or inward, e.g. for a wall or a clearance.

**Prerequisite:** Active sketch edit mode

**Sample call:**

```json
{}
```

---

### `sketch_trim`

Trim an entity of the open sketch. `closest` removes the piece at `point_mm` up
to the nearest crossings (a piece that crosses nothing is deleted); `corner`
trims or extends `entity` and `other` until they meet. Every reply lists the
sketch's segments (`id`, `kind`, `start_mm`, `end_mm`, `length_mm`) and the IDs
`added` and `removed`; unchanged entities keep their IDs.

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `entity` | `str` | ✅ | — | The entity's ID, e.g. `Line_1` |
| `point_mm` | `List[float]` | ✅ | — | Sketch `[x, y]` in mm on the piece (or between the two, for corner) |
| `mode` | `str` | — | `closest` | `closest` or `corner` |
| `other` | `str` | for corner | — | The second entity |

```json
{"entity": "Line_1", "point_mm": [45, 0]}
```

---

### `sketch_extend`

Extend an entity from the end nearest `point_mm` until it meets the next
entity; the sketch is read back as for `sketch_trim`.

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `entity` | `str` | ✅ | — | The entity's ID |
| `point_mm` | `List[float]` | ✅ | — | Sketch `[x, y]` in mm near the end to extend |

---

### `sketch_fillet`

Round the corner where two entities meet with an arc of `radius_mm`. Each is
cut back and the arc is added (`added`); the sketch is read back as for
`sketch_trim`.

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `entity` | `str` | ✅ | — | One entity at the corner |
| `other` | `str` | ✅ | — | The other entity at the corner |
| `radius_mm` | `float` | ✅ | — | The fillet radius |

A 60 x 40 mm profile with one corner filleted R10 and extruded 10 mm:
23 785.4 mm³, as 24 000 − (100 − 25π) × 10 gives (measured live).

---

### `sketch_chamfer`

Bevel the corner where two entities meet. `distance_mm` cuts back `entity`;
then `angle_deg` from `entity` (45 by default) or `distance2_mm` along
`other`.

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `entity` | `str` | ✅ | — | The entity `distance_mm` is measured along |
| `other` | `str` | ✅ | — | The other entity at the corner |
| `distance_mm` | `float` | ✅ | — | The cut along `entity` |
| `angle_deg` | `float` | — | 45 | The bevel's angle from `entity` |
| `distance2_mm` | `float` | — | — | The cut along `other`, instead of an angle |

---

### `sketch_split`

Split an open entity in two at a sketch point on it. The entity keeps its ID
on one piece; the other piece is `added`.

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `entity` | `str` | ✅ | — | The entity's ID |
| `point_mm` | `List[float]` | ✅ | — | Sketch `[x, y]` in mm on the entity |

---

### `add_sketch_text`

Write a line of text in the open sketch, starting at a sketch point on its
baseline. Close the sketch and extrude it to raise the letters, or cut it to
engrave them. The text is read back: string, position, height, font and its
outline edge count. An unknown font name is drawn in a substitute font.

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `text` | `str` | ✅ | — | One line, at most 200 characters |
| `x`, `y` | `float` | ✅ | — | Sketch point in mm where the text starts |
| `height` | `float` | — | document's | Character height in mm |
| `font` | `str` | — | document's | Font name, e.g. `Arial` |
| `bold`, `italic` | `bool` | — | document's | Style |

```json
{"text": "MCP", "x": 10, "y": 15, "height": 8, "font": "Arial"}
```

---

### `add_arc_3_point`

Draw an arc from `start_mm` to `end_mm` through `through_mm` (sketch mm)
when you know points on it rather than its centre (`add_arc`). The reply
gives the centre, radius and length; three points on one line are refused.

```json
{"start_mm": [-20, 0], "end_mm": [20, 0], "through_mm": [0, 20]}
```

---

### `sketch_intersection_curve`

Add the curves where the open sketch's plane cuts model faces (Intersection
Curve): a model point on each face (mm, as `list_faces` reports). The
sketch is read back like `sketch_convert_entities`.

```json
{"face_points_mm": [[0, 0, 10], [0, 0, 0], [0, 20, 5], [0, -20, 5]]}
```

---

### `sketch_convert_entities`

Project a face's outline (a model point on the face) or chosen edges (a model
point on each) into the open sketch. An edge already in the sketch is not
added twice (`skipped_duplicates`).

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `face_point_mm` | `List[float]` | one of | — | Model `[x, y, z]` in mm on the face |
| `edge_points_mm` | `List[List[float]]` | one of | — | Model points, one on each edge |

```json
{"face_point_mm": [30, 20, 0]}
```

---

### `sketch_tutorial_simple_hole`

Demonstrate the sketch steps: draw a 5 mm circle at the origin on the Top plane and close the sketch.

**Prerequisite:** SolidWorks running

**Sample call:**

```json
{}
```

---

