# Workflows

Tool sequences for the common jobs, with the check to make after each
step. Values are examples; sizes are millimetres.

## A plate with a hole and rounded top edges

1. `create_part` with `name: "plate"`.
2. `create_sketch` with `plane: "Top"`.
3. `add_rectangle` from (-50, -30) to (50, 30).
4. `exit_sketch`.
5. `create_extrusion` with `depth: 10`. Check `measured_change`: the box
   should grow to 100 x 10 x 60 (a Top-plane sketch extrudes along y).
6. `create_sketch` with `plane: "Top"`, then `add_circle` at (0, 0) with
   `radius: 5`, then `exit_sketch`. The reply names the sketch, e.g.
   "Sketch2".
7. `create_cut_extrude` with `sketch_name: "Sketch2"`,
   `end_condition: "ThroughAll"`, `depth: 10`. A sketch under the body is
   cut the other way automatically (`direction_flipped: true`). Check that
   the volume dropped by about π·5²·10 ≈ 785 mm³.
8. `select_face_edges` with `side: "top"` and `edge_type: "linear"`, then
   `add_fillet` with `radius: 2` and `edge_names: []`.
9. `verify_model` with `bounding_box_mm: [100, 10, 60]`,
   `solid_body_count: 1`, `feature_count: 3`, and a `volume_mm3` with a
   `relative_tolerance` wide enough for the fillets.
10. `set_material` (find the exact name with `list_available_materials`),
    then `save_part` with a `file_path` ending in `.sldprt`.

## Sketching somewhere other than the three planes

`create_reference_plane` with `reference: "Top Plane"` and `offset: 10` makes
a plane 10 mm up; its name (e.g. "Plane1") goes into `create_sketch`.

- At an angle: `create_axis` first (its reply names the axis, e.g. "Axis1"),
  then `reference`, `angle` (degrees) and `axis`.
- On or off a face, sloped or not: `face_point`, a point on the face in mm,
  with `offset` (0 puts the plane on the face).

An axis anywhere (a hinge or joint off the origin): `create_axis` with
`through_mm` and one of `reference` ("z"), `direction` ([1, 1, 0]) or
`to_mm` (a second point). The reply reads the axis back; its name goes into
`pattern_circular` or `create_reference_plane`'s `axis`.

## A bent plate or other wall from an open outline

Draw the outline as an open chain of `add_line` (the plate's centreline or
one edge), `exit_sketch`, then `create_extrusion` with `thin_feature: true`,
`thin_thickness` and `thin_side` (`"one_side"`, `"other_side"` or `"mid_plane"`).
`both_directions: true` extrudes half the depth each side of the sketch
plane; the reply's `end_condition` says `MidPlane`.

## A revolved part (a knob or a shaft)

1. `create_sketch` on "Front".
2. Draw half the profile with `add_line` (closed), and the axis with
   `add_centerline` along it.
3. `exit_sketch`, then `create_revolve` with `angle: 360`. It uses the sketch
   you just closed and the centreline in it.

## A ring of holes

1. One sketch on the face's plane: `add_circle` for the first hole at its
   radius from the origin.
2. `sketch_circular_pattern` with that circle's `id` and `count: 6`. The
   centre is always the sketch origin.
3. `exit_sketch`, then one `create_cut_extrude`.

Don't use `pattern_circular` on a cut: it reports an error unless the
volume grows.

## Changing an existing model

1. `open_model`, then `list_features` and `list_model_dimensions`.
2. `set_dimension` with the full name (e.g. "D1@Boss-Extrude1") and the new
   value in mm (degrees for an angle).
3. `rebuild_model`: an error names each failing feature and how to fix it.
4. `verify_model` with the new expected size.

To turn a feature off without deleting it, `suppress_feature`. After
`delete_feature`, call `list_features`: dependents may have gone too.

## An assembly

To cut a mold, position the cores so they intersect the mold part. Use
`list_components` for the top-level instance names. Call `create_mold_cavity`
with `mold_component` and `core_components`. For a shrinkage allowance, set
`scale_percent` and `scale_about`. Check the removed volume before saving
the modified mold part.

For repeated parts, use `insert_components` with 1 to 100 entries in
`items`. Give `file_path`, `x_mm`, `y_mm` and `z_mm` for each origin.
Add `configuration` and `fixed` as needed. Check the retained names before
retrying a failed batch.

To work inside a saved child, pass its instance name from `list_components`
as `subassembly` to `add_mate`, `list_mates` or `delete_mate`. Use local
component names. Adding or deleting saves the entire child file and
rebuilds the parent.

1. Save each part first (`save_part`): `insert_component` takes a file path.
2. `create_assembly`, then `insert_component` for each part, with a
   position in mm. The position places the part's bounding-box centre;
   `anchor: origin` places its origin, and `rotation` [rx, ry, rz] (degrees
   about X, then Y, then Z) turns it. `set_component_transform` moves or
   turns one later; `get_component_transform` reads where it is.
   `configuration` shows one of the part's configurations;
   `set_component_configuration` switches it later.
3. `list_components` for the instance names (e.g. "plate-1").
4. `add_mate` between components. Each side is a reference plane or axis
   name (`entity_a`: "Front Plane", "Axis1") or a face (`face_a`: a point on
   it, in mm, in that part's own coordinates, as you modelled it). A pin in a
   hole: `concentric`, a point on the pin's round face and one on the hole's
   wall. A joint with a range of travel: a `distance` or `angle` mate with
   `min_distance`/`max_distance` or `min_angle`/`max_angle`. `lock` holds two
   components together as they stand (no entities). The reply's `mate.name`
   is what `edit_mate`, `sweep_mate` and `delete_mate` take.
   The first part inserted is fixed. To let mates move it, or to hold a part
   still, use `set_component_state` (`fixed`); to let a sub-assembly's own
   mates move in the main assembly (a crank that turns), `flexible: true`.
   `list_mates` shows the mates; `edit_mate` changes a distance or angle or
   flips a mate (the reply names the components that moved); `delete_mate`
   removes one.
   Use `measure_clearance` with `component_a` and one or more names in
   `component_b`. At zero gap, inspect overlap with `check_interference`.
   Use `sweep_mate` with `name`, `start`, `end`, `steps` and optional
   `clearance_pairs` to sample a joint in mm or degrees. Negative distances
   temporarily flip the mate across configurations. Verify restoration.
   Only the sampled poses were checked. Contact counts as a collision; for
   parts that touch while they move (a slide on its way, a screw in its
   nut) give `count_contact: false`, and only overlaps count.
   Poses (an arm folded, extended): `add_configuration` for each, then, with
   it active, `edit_mate` with `configurations: "this"` (a value in every
   configuration gives them all the same pose) or `set_component_transform`
   for a free component. Save the assembly and run
   `verify_configuration_poses`: it reopens the file and compares every
   configuration's placements and lists any component that moved.
   For an exploded view: `add_explode_step` (components, an axis such as
   `x` or `-z`, `distance_mm`), `list_explode_steps`, `set_exploded`
   (false to collapse) and `delete_explode_step`; `auto_explode` lets
   SOLIDWORKS choose the moves (only while there are no steps); it strings
   a big assembly out in one long line, so use steps for a drawing.
   `add_exploded_view` starts another, empty view (a partial explode);
   steps go into the current view. Each configuration has its own views
   (`add_configuration` works on assemblies): `set_exploded` with `view`
   shows one, switching configuration if it belongs to another. Replies
   list every configuration's views.
5. `check_interference`, then `verify_model` with `component_count`,
   `mate_count` and `no_interference: true`.
6. Use `save_assembly` with `save_references` to save modified parts silently.
   Use `pack_and_go_assembly` for a self-contained folder.

To repair many links, close the assembly and call `replace_references` with
`document_path` and either `folder_map` or `replacements`. Set `all_levels`
to edit nested assemblies too. Close same-named open files and run
`list_references` again if they hide the stored paths. Earlier changes
remain on disk if a write fails.

## Cable routing

Enable SOLIDWORKS Routing and Start Up in Tools > Add-Ins. Restart SolidWorks.
Save the assembly. Call `create_route` with `connector_path`, an optional
`configuration` and `points_mm` such as [[100, 0, 0], [100, 50, 0]].
Each point is relative to the connector stub end. Set `relative_to_stub`
to false for absolute coordinates. To continue from the last point to a
second connector, set `end_component` to its top-level instance name
from `insert_component` or `list_components`. Use `list_routes` to check lengths,
bends and wire endpoints.

## A drawing

The whole drawing in one call: `generate_drawing_package` with the saved
model's `model_path`. It makes an A3 drawing with views, dimensions, title
block and notes, checks nothing overlaps, and saves it with a PDF.

Step by step instead:

1. `create_drawing`, `create_drawing_view`, then `update_sheet_format`
   (paper, scale, projection).
2. `create_projected_view`, `create_section_view`, `create_detail_view`
   from model points.
3. `insert_model_dimensions`, `add_dimension` and `add_hole_callout` for what
   it misses, then `arrange_dimensions` (it reports any overlap it couldn't
   clear).
4. `auto_center_marks`, `add_note`, and for an assembly `insert_bom_table`.
5. `update_title_block`, then `validate_drawing_completeness` until it
   reads complete.
6. `save_file` with a `.slddrw` path, and `export_pdf`.

Details: [drawings.md](drawings.md).

## Exporting

`export_step`, `export_stl` and the other `export_*` tools write the active
document. Match the extension to the format.

For `export_stl`, default output is fine, binary and in millimetres.
Set `units` to match the importer and `binary` to false for ASCII.
For a volume check, set `max_volume_error_pct`. The file stays on disk
if the check fails. Read the reported volumes. To refine curved faces,
set `quality` to custom and supply both `deviation_mm` and `angle_deg`.
Try 0.01 mm and 5 degrees, then reduce them if needed. A volume match
alone cannot verify local detail.


`export_image` saves a picture in a chosen view: useful to show the user the
result. To show the inside, cut the view first with `set_model_section`
(a plane and an offset; the model is not changed), then `clear_model_section`.
`set_view` turns the model on screen to a standard view, zooms to fit and
sets the display mode (wireframe, hidden lines, shaded); `get_view` reads
it.

## A thread that is really cut

`add_cosmetic_thread` is enough for a drawing. For a thread that shows in
the model, in a section and in the mass:

1. Model the shaft at the thread's major diameter.
2. Sketch a circle of about the pitch diameter on the plane at the thread's
   start, `exit_sketch`, then `create_helix` with `defined_by:
   "height_and_pitch"`, `height_mm`, `pitch_mm` and `start_angle_deg` so the
   helix starts where the section will be drawn (90 starts it on +Y for a
   circle on the Right plane).
3. Sketch the groove's closed section on a plane through the axis, at the
   helix's start: for a trapezoidal thread, a trapezoid from the root to
   just outside the shaft.
4. `create_cut_sweep` with `path` the helix's name (`data.feature`, e.g.
   "Helix/Spiral1") and `profile` the section.

Check it: the volume removed is the section's area times 2 pi times the
radius of its centroid times the number of turns. A 4 mm pitch thread 161 mm
long on a 16 mm shaft removed 7171.0 mm3 against 7172 by hand (measured
live). Give the thread a relief groove at its start, so the cut begins in
air, and keep it to what the model needs: every turn adds faces.
