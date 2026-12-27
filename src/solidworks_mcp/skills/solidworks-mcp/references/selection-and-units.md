# Selection and units

## Units, tool by tool

Millimetres and degrees everywhere, except:

| Takes or returns metres | What |
| --- | --- |
| `add_fillet`, `add_chamfer` | the `"x,y,z"` and `"face:x,y,z"` specs in `edge_names` |
| `measure_entities` | the entity coordinates you pass, and `distance_m`, `length_m`, `area_m2` and the other results |
| `list_model_dimensions` | `system_value` (metres or radians); `value` is in the document's units |

Points in mm, for contrast: `select_face_edges` `point`,
`create_reference_point` `x`/`y`/`z`, `insert_component` `x`/`y`/`z`, and
the sketch tools. `get_selected_entities` reports in mm (`center_mm`,
`length_mm`).

`set_dimension` and `get_dimension` use millimetres for a length, degrees
for an angle and a plain number for a count (pattern instances); the reply's
`units` says which. `set_units` changes what the document shows, not what
the tools take.

Mass is in kg, volume in mm³, moments of inertia in kg·m² about the centre
of mass.

## Planes and model axes

| Sketch plane | Extrudes along | `select_face_edges` side facing that way |
| --- | --- | --- |
| Front (XY) | z | front (+Z) / back (-Z) |
| Top (XZ) | y | top (+Y) / bottom (-Y) |
| Right (YZ) | x | right (+X) / left (-X) |

`verify_model`'s `bounding_box_mm` is [x, y, z] in these axes, so a
100 x 60 rectangle on the Top plane extruded 10 mm is [100, 10, 60].

Any plane name `create_reference_plane` returned works in `create_sketch`. A
name that matches no plane is an error that lists the document's planes.

## Picking faces and edges

In order of reliability:

1. **The user's selection.** When they point at something, call
   `get_selected_entities` and use what it reports. `add_fillet` and
   `add_chamfer` with empty `edge_names` act on the current selection.
2. **`select_face_edges`.** Every edge of one face, by `side` (the furthest
   flat face that way), a `point` on the face in mm, or a `plane` the face
   lies on. `edge_type: "circular"` picks hole rims, `"linear"` the straight
   edges. Then fillet or chamfer with empty `edge_names`.
3. **A face spec.** `"face:x,y,z"` (metres) in `edge_names` treats every edge
   of the face containing that point.
4. **An edge point.** `"x,y,z"` (metres) picks the nearest edge. Avoid it
   where two faces meet at the point (a hole rim on a flat face): it can
   pick a different edge.

Selection is fragile: anything that selects or rebuilds in between clears
it, including `calculate_mass_properties`, `rebuild_model`,
`measure_entities`, and `verify_model` when it checks `mass_kg`. Select immediately before the tool that uses it.

`select_feature` selects a feature, sketch, plane or component by name, for
the tools that act on a selection.

## Finding a described face with `list_faces`

When the user names a face by what it is rather than by clicking it, read
the part's faces first. `list_faces` changes nothing; every face has:

| Field | Use |
| --- | --- |
| `surface` | `plane`, `cylinder`, `cone`, `sphere`, `torus` or `other` |
| `radius_mm`, `axis`, `axis_point_mm` | cylinders and cones; `half_angle_deg` for cones (a 90° countersink is 45) |
| `convexity` | cylinders: `internal` = a hole or bore, `external` = a shaft or boss |
| `normal` | planes: the outward direction (`[0, 1, 0]` is the top face) |
| `loop_count` | 2 or more = the face has holes in it (an annular face) |
| `area_mm2`, `box_mm` | size and position, mm |
| `adjacent_faces` | indices of faces sharing an edge (a hole's wall lists the faces it goes through) |
| `point_on_face_mm` | a point on the face itself, never in a hole (mm) |
| `point_source` | `tessellation`; `box_center` means a fallback that may sit on an edge |
| `face_id` | names the same face in later calls and after rebuilds |

`groups` lists sets of equal faces, e.g. "2 internal cylinders, radius 4 mm,
axis [0, 1, 0]" - usually the answer to "the bolt holes". Filter with
`surface_type` (e.g. `["cylinder"]`) and `min_area_mm2` on big parts;
`truncated` says when `limit` cut the list.

When a group has more members than the request needs ("the left hole"),
tell them apart by `point_on_face_mm` / `box_mm` along the axis the user
means, and say which one you picked.

To act on the face, pass `point_on_face_mm` as the `point` of
`select_face_edges` (then `add_fillet`/`add_chamfer` with empty
`edge_names`) or as an `add_mate` face point - both take mm. Do not pass it
as a `"face:x,y,z"` spec: that one is in metres.

## Sketch entities

Each sketch tool returns an `id` (e.g. "Line_1"). `add_sketch_constraint`,
`add_sketch_dimension`, `sketch_mirror`, `sketch_offset` and the sketch
patterns take these ids. A rectangle also returns `sides`: give
`add_sketch_constraint` and `add_sketch_dimension` one of those four ids
(`bottom`, `right`, `top`, `left`), as they take a single line.
`check_sketch_fully_defined` says whether the sketch still has free geometry. Use `fully_define_sketch` before `exit_sketch`
to infer relations and add dimensions from the origin. Review the result for
unintended constraints. Set `dimensions` to false to add only relations.
