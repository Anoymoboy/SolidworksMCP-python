---
name: solidworks-mcp
description: How to build and check SolidWorks parts, assemblies and drawings with the SolidWorks MCP server's tools. Use whenever you call its tools (create_part, create_sketch, create_extrusion, verify_model, generate_drawing_package and the rest), plan a CAD model, or recover from one of its errors.
---

# Using the SolidWorks MCP server

These tools drive a real SolidWorks session through its API. Each tool's own
description says what it does and what it needs; this skill covers what
spans tools: the order to call them in, units, choosing faces and edges,
checking the result, and what doesn't work yet.

## Before anything

- Call `get_model_info` first. It says which document is active (it follows
  a switch the user made in the SolidWorks window). `list_open_documents`
  lists every open document; `activate_document` switches.
- Call tools one at a time and wait for each result. The server pauses
  after every SolidWorks call on purpose: driving SolidWorks back-to-back
  crashes it.

## The build order

A solid feature always comes from a closed sketch:

1. `create_part` (or `open_model` for an existing file).
2. `create_sketch` on a plane: "Front", "Top", "Right", or a plane from
   `create_reference_plane`. Don't pass `sketch_name`; the reply gives
   SolidWorks' own name for the sketch.
3. Draw: `add_rectangle`, `add_circle`, `add_line`, `add_arc`, `add_polygon`,
   and so on. For a revolve, add the axis with `add_centerline` in this
   sketch.
4. `exit_sketch`.
5. The feature: `create_extrusion` (add material), `create_cut_extrude`
   (remove it), `create_revolve`, `create_sweep`, `create_loft`.
   `create_extrusion` and `create_revolve` use the sketch you just closed,
   whatever name you pass, so call them straight after `exit_sketch`.
   `create_cut_extrude` takes `sketch_name`; pass it.
6. Then edge treatments: `select_face_edges`, then `add_fillet` or
   `add_chamfer` with empty `edge_names`.
7. Finish with `verify_model` (see "Check the result").
8. `set_material`, then `save_part` with a `file_path`.

Repeat 2-5 for each feature. For holes in a ring or a row, draw every
circle in one sketch (`sketch_circular_pattern`, `sketch_linear_pattern`)
and cut once: `pattern_circular` and `mirror_feature` can't repeat a cut yet.

Worked sequences for parts, assemblies and drawings:
[references/workflows.md](references/workflows.md).

## Units

Inputs are millimetres and degrees, with two exceptions that take metres:
the `"x,y,z"` and `"face:x,y,z"` point specs in `add_fillet` and
`add_chamfer` `edge_names`, and every coordinate and result of
`measure_entities`. When a field's description says metres, believe it.
Details and the model axes: [references/selection-and-units.md](references/selection-and-units.md).

## Choosing faces and edges

- To treat the edges of one face, use `select_face_edges` (by `side`, a
  `point` in mm, or a `plane`), then `add_fillet` or `add_chamfer` with empty
  `edge_names`. Do it right before the fillet: anything that rebuilds or
  selects in between (including `calculate_mass_properties`) clears the
  selection.
- If the user says "this face" or "these edges", call
  `get_selected_entities` to read what they clicked rather than guessing.
- If the user *describes* a face ("the two bolt holes", "the ring-shaped end
  face", "the bore"), call `list_faces` first and pick by geometry, not by
  guessed coordinates: `surface`, `radius_mm`, `convexity` (`internal` = a
  hole), `loop_count` (a face with holes has 2+), `normal`, and `groups` for
  sets of equal faces. Then act with its `point_on_face_mm` (mm): the `point`
  of `select_face_edges`, or an `add_mate` face point. Never pass it as an
  `add_fillet` `"face:x,y,z"` spec - that one is in metres.
- A point on an edge where two faces meet can pick the wrong edge; give a
  point inside a face (`"face:x,y,z"`) instead.

## Sheet metal

Start a sheet metal part with `create_base_flange` from a sketch, never by
extruding a solid: a closed profile gives a plate, an open L or U profile
needs `depth_mm`. Then `add_edge_flange` and `add_hem` on straight edges,
each named by a point in **mm**. When a drawing gives a bend allowance, bend
deduction, bend table or gauge, pass it to `create_base_flange`
(`bend_calculation` plus its one value, or `gauge_table_path` and `gauge`);
`set_sheet_metal_bend_parameters` changes it later, every bend included. Read
it back with `get_sheet_metal_parameters` (thickness, bend radius, bend
calculation, gauge, bend count)
and check the blank with `set_sheet_metal_flat` or `export_flat_pattern`;
`get_cut_list_properties` reads the flat pattern's Bounding Box Length, Width
and Area as SOLIDWORKS reports them.
A hem's `length_mm` is its overall depth from the fold; the default `inside`
keeps the fold within the edge, `outside` puts it beyond.
To close the end of a channel or a box, where the flange wraps round the
bends, use one `add_miter_flange` per end: a point on every edge of the chain
(bend arcs included) and a profile line starting at an end of the first edge,
plus `gap_mm` and `trim_side_bends` if the drawing gives them. Edge flanges that
only meet on straight edges go in one `add_edge_flange` call with
`one_feature: true`; separate calls overlap at the corner. To close a box's
corner instead, add the flanges in separate calls and then `add_closed_corner`
on the end face of the flange to extend (`underlap` stops it `gap_mm` short of
the other flange, `overlap` runs it flush over the other). To bend a flat
face along a line use `add_sketched_bend`; for a Z-step use `add_jog`, which
builds two sketched bends and places the second from the part's bend
calculation. Pick the inside edge
of a face to fold an edge flange into the part.

## Weldments

A weldment is a frame of structural members (tube, pipe, angle, beam) laid
along sketch lines. Draw the path first: `create_3d_sketch`, one
`add_3d_line` per member (points in **mm**; each call returns the line's
segment name, `Line1`...), then `exit_sketch`. A flat frame can use a 2D
sketch instead. Find the profile with `list_weldment_profiles` (give a
standard to see its sizes), then `add_structural_member` with the sketch,
the profile (`standard`, `profile_type`, `size`) and `groups`. The first
member turns the part into a weldment.

Groups decide how members meet. A group is a chain of connected segments
without branches (a rectangle) or a set of parallel segments; members meeting
at a T or a cross go in different groups. Each group's corners are mitred
unless `corner_treatment` is `none`, and a later group is trimmed against the
earlier ones (a leg stops at the frame tube's face). `gap_within_group_mm`
opens the mitred corners, `gap_other_groups_mm` the trims. Check each
member's length in the result's members list (the cut list's LENGTH: a mitred
member's outer length) or with `get_cut_list_properties`.

For a butt joint, build the members with `corner_treatment` `none`, then join
each corner with `trim_extend_members` ("end_butt1": the member to trim stops
at the other's face; "end_butt2": the reverse; `gap_mm` for a weld gap).
"end_trim" cuts a member where it crosses another and keeps both pieces. Close
an open tube end with `add_end_cap` and stiffen a corner with `add_gusset`.
These three name members and faces by a point in **mm** on a flat face of the
member, as the sheet metal tools do.

To change a member later (a bigger tube, another profile, a group's corner
treatment, gaps or rotation), read it with `get_structural_member` and change
it with `edit_structural_member`; trims, caps and gussets follow. The feature
is renamed after its new profile, so use the `feature` the edit returns.

When the drawing calls for a profile the library lacks, draw its cross-section
in a 2D sketch on a plane through the origin (the origin is where the path
runs), `exit_sketch`, and save it with `create_weldment_profile` under a
standard, type and size. That closes the profile document: `create_part` for
the weldment, then use the profile like any other. A weldment can mix several
member features, custom profiles and plates (extrude with `merge_result`
false so the plate stays its own body); each gets its own cut list folder.

The cut list groups identical bodies into folders. `manage_cut_list` with no
input updates it and lists the folders (name, quantity, length). Give
`folder` with `rename_to`, `properties` (e.g. FINISH) or `exclude` to change
one, and `automatic` / `automatic_update` for the settings. For the drawing,
save the part, `create_drawing`, add a view of it, then
`insert_weldment_cut_list` with the view's name: one row per folder that is
not excluded (ITEM NO., QTY., DESCRIPTION, LENGTH). Check the rows against
the drawing's cut list.

## Check the result

A tool returning `status: success` means SolidWorks accepted the call, not
that the geometry is what you meant. After a feature:

- `create_extrusion`, `create_revolve` and `create_cut_extrude` return
  `measured_change` (volume and bounding box before and after). A cut whose
  volume didn't drop, or an extrusion whose box didn't grow as planned, is
  wrong even though it succeeded.
- At the end, call `verify_model` with what you expect: `bounding_box_mm`,
  `volume_mm3`, `mass_kg`, `feature_count`, `solid_body_count`, and for an
  assembly `component_count`, `mate_count`, `no_interference`. Work out the
  expected values before building. A `fail` verdict still has
  `status: success`; read `verdict`.
- For one size, `measure_entities` or `get_dimension`.

## When something fails

Every error carries `error_type` and a `hint`; follow the hint. The common
ones, and `rebuild_model`, `undo` and what to tell the user:
[references/errors-and-limits.md](references/errors-and-limits.md).

## Simulation (linear static)

To answer "how far does it move / will it hold" on a part:

1. `list_faces` to find the faces from the description (bolt holes =
   `internal` cylinders in a group; a ring-shaped end face = a plane with
   `loop_count` 2).
2. `create_study`, then `set_study_material` if the part has no material or
   the problem names one.
3. `add_fixture` and `add_load` with those `face_id`s. Loads are N (force,
   total over the faces) or MPa (pressure); `normal` pushes into the face.
   Check each reply's `faces` (surface, area) is what you meant. A hinge goes
   on hole cylinders (`fixture_type: "hinge"`), a roller on flat faces; a
   force at a point is `add_remote_load`. "H-adaptive" is `create_study`
   `adaptive: "h"`; a sheet-metal part meshes as a shell unless you first
   call `create_solid_copy`.
4. `list_studies` to confirm material, one fixture, one load; `run_study`
   (it meshes with the defaults - high quality, default size - if you did not
   call `mesh_study`).
5. `get_study_results`. Before reporting, compare with a hand estimate (axial:
   F L / E A; cantilever: F L^3 / 3 E I): a wrong face gives a plausible,
   wrong number.

Details, units and limits: [references/simulation.md](references/simulation.md).

## What doesn't work yet

- Every tool has a support level, in its tags (`level:stable`, `level:beta`,
  `level:experimental`, `level:planned`). A beta tool works but has a known
  gap, and an experimental one hasn't been checked on real SolidWorks: their
  description opens with "Beta: ..." or "Experimental: ...", and a successful
  result carries the same sentence as `warning`. Read it, and check the
  result (`verify_model`, `list_features`) before building on it.
- 40 tools are planned: registered, but nothing implements them. Their
  description says "Not available yet" and every call returns
  `not_supported`. Use the tool their description names instead.
- Some tools ignore some of their inputs, and a few behave in ways you must
  work around. The list, with the workaround for each:
  [references/errors-and-limits.md](references/errors-and-limits.md).

## When to write VBA instead

Only when no tool does the job (a shell, an option a tool doesn't expose):
[references/vba-fallback.md](references/vba-fallback.md). The `generate_vba_*`
tools return macro text for the user to run; they don't change the model.
