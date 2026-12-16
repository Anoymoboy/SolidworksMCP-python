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

- Before saving or restarting, call `list_unsaved_documents`. Review every
  changed file and choose a path for any new document. Check again after saving.
- If SolidWorks slows down, call `get_solidworks_health` and review any
  dialog. Save, then `restart_solidworks` frees memory and reopens files.
- Save `get_solidworks_options` before `set_solidworks_options`; `set_addin`
  takes a CLSID from `list_addins`. Never unload an add-in in use.

- Call `get_model_info` first. It says which document is active (it follows
  a switch the user made in the SolidWorks window). `list_open_documents`
  lists every open document; `activate_document` switches.
- Call tools one at a time and wait for each result. The server pauses
  after every SolidWorks call on purpose: driving SolidWorks back-to-back
  crashes it.

## Export

Neutral and mesh exports clear the selection and report how many entities
they cleared. An extrude can leave a body selected. Set `selected_only` to
true only when you want that selection exported. The reply gives the number
of selected entities. An empty selection stops the export.

## File exchange

After export, run `validate_export` with `file_path` while the source is active.
Check the match flag and problem list. STL checks volume only and assumes
millimetres. For vendor parts, inspect `import_model` for sheets, load
warnings and body names. Use `bodies` to keep names or 1-based indexes
(solids first) before saving.

## The build order

A solid feature always comes from a closed sketch:

1. `create_part` (or `open_model` for an existing file; `import_model` for a
   STEP, IGES or Parasolid file, checked by its volume and box;
   `import_dxf` for a DXF/DWG profile: a part with its sketch selected,
   checked by its size, ready to extrude). To turn files on disk into
   STEP, STL, PDF and so on without building anything, use
   `convert_file_format` (one file) or `batch_export` (a folder).
2. `create_sketch` on a plane: "Front", "Top", "Right", or a plane from
   `create_reference_plane`. Don't pass `sketch_name`; the reply gives
   SolidWorks' own name for the sketch.
3. Draw: `add_rectangle`, `add_circle`, `add_line`, `add_arc`, `add_polygon`,
   and so on. For a revolve, add the axis with `add_centerline` in this
   sketch.
   For a parabolic arc, call `add_parabola` with `focus_x`, `focus_y`,
   `apex_x`, `apex_y`, `start_x`, `start_y`, `end_x` and `end_y` in sketch mm.
   Use distinct endpoints and keep the focus separate from the apex.
4. `exit_sketch`.
5. The feature: `create_extrusion` (add material), `create_cut_extrude`
   (remove it), `create_revolve`, `create_sweep`, `create_loft`.
   `create_extrusion` and `create_revolve` use the sketch you just closed,
   whatever name you pass, so call them straight after `exit_sketch`.
   `create_cut_extrude` takes `sketch_name`; pass it.
6. Then edge treatments: `select_face_edges`, then `add_fillet` or
   `add_chamfer` with empty `edge_names`; and the part features below
   (shell, draft, rib, holes, patterns).
7. Finish with `verify_model` (see "Check the result").
8. `set_material`, then `save_part` with a `file_path`.

Repeat 2-5 for each feature. For holes in a row or a grid, use
`pattern_linear` on the cut, or `add_hole` with every centre; for a ring,
`create_axis` and `pattern_circular` on the cut; `mirror_feature` mirrors a
cut or a boss.

To fix a profile in the open sketch: `sketch_trim` (cut a piece back to its
crossings, or `corner` to make two lines meet), `sketch_extend` (run a line on
to the next one), `sketch_convert_entities` (a face's or edges' outline from
the model), `sketch_intersection_curve` (where the sketch plane cuts
faces), `sketch_fillet` / `sketch_chamfer` (round or bevel the corner of
two lines), `sketch_split` (cut a line in two at a point). Each lists the
sketch's segments; unchanged IDs stay valid. `add_sketch_text` writes
lettering; extrude or cut the closed sketch to raise or engrave it.

Worked sequences for parts, assemblies and drawings:
[references/workflows.md](references/workflows.md).

## Part features

Each reports `change` (volume and solid body count before and after); a
feature SolidWorks builds that changes nothing is deleted and reported as
`feature_not_built`. Compare `volume_delta_mm3` with your estimate.

- **Hollow part** (box, cup, housing): `add_shell` with the open faces in
  `faces_to_remove` and `thickness_mm` (walls inside, or `outward`).
- **Taper for a mould**: `add_draft` with the side faces, the `neutral`
  face that keeps its size (often the bottom) and `angle_deg`. By default
  the faces lean out (`material: "added"`); `reverse` leans them in.
- **Gusset or web**: sketch an open line across the walls on a plane
  through them, `exit_sketch`, then `add_rib` with `thickness_mm`.
- **Label or logo on a cylinder**: closed contours on a plane facing the
  face, `exit_sketch`, then `add_wrap` with a point on the face, `kind`
  (emboss, deboss or scribe) and `thickness_mm`.
- **Groove, channel or tapered pocket**: `create_cut_revolve` (a closed
  profile and a centreline in one sketch), `create_cut_sweep` (a `path`
  sketch and a profile at its start, or `circular_diameter_mm`),
  `create_cut_loft` (two or more `profiles` on their own planes, in order).
- **Rows and grids**: `pattern_linear` with the seed feature's name, a
  direction (a point on a straight edge, or an axis or plane name), `count`
  (seed included) and `spacing_mm`; `direction2` for a grid. If it reports
  `feature_not_built`, the instances fell off the part: add `reverse`.
- **Standard holes (ISO)**: `add_hole` with the centres on one flat face:
  `simple` (`diameter_mm`, through or `blind` with `depth_mm`),
  `counterbore` or `countersink` (`size` such as "M6", through), `tapped`
  (`size`, blind; it carries a cosmetic thread). A tapped hole is cut at
  the thread diameter to the thread depth.
- **Thread on a shaft**: `add_cosmetic_thread` on its end edge, `size`
  and `length_mm` (no volume change).
- **Several bodies**: build them with `create_extrusion` and
  `merge_result: false`, then `combine_bodies` (`add`, `subtract` with
  `main_body`, `common`), each body by a point on its face; or
  `split_body` with a plane.

## Variants and driven sizes

- **Variants** (a short and a long version): `add_configuration` copies the
  active configuration and leaves the copy active; change a size in it
  alone with `set_dimension` and `configurations: ["Long"]` (`"all"` for
  every configuration; without it, the active one only). `get_dimension`
  with `configuration` reads another configuration without switching;
  `activate_configuration` switches; `delete_configuration` refuses the
  active one. A whole family at once: `create_design_table` (dimension
  names and a row of values per configuration; needs Excel), then
  `edit_design_table` and `read_design_table`.
- **Driven sizes**: `add_equation` with `"Width" = 60` (a global variable),
  then `"D1@Sketch1" = "Width" / 2` (full names from
  `list_model_dimensions`; names in double quotes, mm). Change the design
  with `edit_equation` on the variable; `list_equations` reads every value
  back. Equations apply to every configuration. A dimension an equation
  drives can't be set with `set_dimension`: edit the equation.

Check each variant's size and volume, not just the reply:
[references/configurations.md](references/configurations.md).

## Drawings

`generate_drawing_package` makes a whole A3 drawing. Step by step: `create_drawing`,
`create_drawing_view`, then section, detail, projected and auxiliary views from model
points; `add_balloons` on an assembly view;
`add_dimension` and `add_hole_callout` for what `insert_model_dimensions` misses;
`update_sheet_format`, `update_title_block`; then `validate_drawing_completeness`,
fixing each finding with the tool it names: [references/drawings.md](references/drawings.md).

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
each named by a point in **mm**. A flange narrower than its edge takes
`start_offset_mm` / `end_offset_mm`; `edit_flange_profile` reshapes one later
(offsets, length, a trapezoid or other outline, a custom relief) and
`set_bend_radius` gives one flange its own radius and K-factor. When a drawing gives a bend allowance, bend
deduction, bend table or gauge, pass it to `create_base_flange`
(`bend_calculation` plus its one value, or `gauge_table_path` and `gauge`);
`set_sheet_metal_bend_parameters` changes it later, every bend included. Read
it back with `get_sheet_metal_parameters` (thickness, bend radius, bend
calculation, gauge, bend count)
and check the blank with `set_sheet_metal_flat`, `check_flat_pattern` (flat
size, and whether flanges unfold onto each other) or `export_flat_pattern`;
`apply_gauge_table` puts a gauge on a part that already exists;
`get_cut_list_properties` reads the flat pattern's Bounding Box Length, Width
and Area as SOLIDWORKS reports them.
A hem's `length_mm` is its overall depth from the fold; the default `inside`
keeps the fold within the edge, `outside` puts it beyond. A hem that stops
short of the edge's ends ("Edit hem width") takes `inset_start_mm` /
`inset_end_mm`; hems meeting at a corner in one call take `miter_gap_mm`.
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
calculation. To cut across a bend, `add_unfold` it (a point on the flat face
that stays put, points on the bends' curved faces), cut, then `add_fold` with
the same fixed face. Flanges and hems need straight edges: no flange along a
curved edge can be built through the API. To turn a solid (a shelled box)
into sheet metal, `convert_to_sheet_metal` with a point on the face that stays
put and a point on each of its edges to bend along; never name the rip edges,
SOLIDWORKS finds them. For a louver, dimple or rib, `insert_forming_tool`
with the Design Library name and the tool's centre on a face you can see, then
`pattern_forming_tool` for a row of them. Pick the inside edge
of a face to fold an edge flange into the part.

## Weldments

A weldment is a frame of structural members laid along sketch lines:
`create_3d_sketch`, `add_3d_line` / `add_3d_arc` per member (mm), `exit_sketch`,
then `add_structural_member` with a profile from `list_weldment_profiles` and
`groups` (a chain or a set of parallel segments per group; members meeting at
a T go in different groups). Join corners with `trim_extend_members`,
`trim_members_to_plane` or `miter_corner`; cap with `add_end_cap`, stiffen with
`add_gusset`; change a member with `get_structural_member` and
`edit_structural_member`; read the cut list with `manage_cut_list`. Groups,
trims, pierce points, custom profiles and the cut list table:
[references/weldments.md](references/weldments.md).

### Benchmark-style weldment questions (weldment benchmark)

- **Build the 3D sketch from views, not angles.** Work each point out from the
  drawing's views. A 100° wall angle in the front and side views leans 10°
  from vertical, so a 700 mm tall top outline is pulled in 700·tan 10° =
  123.43 mm on each side. Give `add_3d_line` / `add_3d_arc` the coordinates.
  Angle dimensions in a 3D sketch do not stay flat to the Front and Right
  planes, which builds a wrong sketch.
- **Read the answers with tools.** `get_sketch_lengths` gives a sketch's
  length (Tools > Measure). `get_mass_properties` gives the whole part's
  mass, after `set_material` (e.g. "1060 Alloy"; `remove_material` takes it off;
  `create_material` makes one no library holds, from a density or `based_on`
  a library material; `get_material_properties` gives its density, modulus
  and strength for hand calculations). `get_body_mass_properties`
  with a point on one member gives that member alone ("select only this
  segment"); `get_component_mass_properties` each assembly component;
  `override_mass_properties` sets a given mass or centre of mass;
  `add_bounding_box` gives the stock size (best fit or square to a plane);
  `cast_rays` gives what a line through the part hits and the wall
  thickness along it; `analyze_geometry` gives every face's draft
  against a pull direction (which faces need draft) or its wall
  thickness. A finish or texture (brushed
  aluminum, oak) is `apply_appearance` (find names with
  `find_appearances`); it changes the look, not the mass.
- **Check the numbers.** A member's volume is its section area times its
  centre-line length when the profile is symmetric:
  - a miter adds as much at the outer corner as it removes at the inner one;
  - a butt pair's long and short members cancel;
  - an arc member uses the arc length.

  So a frame's mass is area × the summed sketch lengths × density. Legs cut
  at a face lose the part beyond that face's plane.
- **A three-member miter** (leg and two rails at one corner) is `miter_corner`.
  SOLIDWORKS makes it by giving every group trim order 1. Its corner treatment
  alone mitres two members and butts the third. With a gap ("3 mm gap"), pass
  `gap_mm: 3`; rails already mitred with each other are handled.
- **A member butting a rail with a gap** ("End Trim, 4 mm gap") is
  `trim_members_to_plane` at the rail's face with `extend: true, gap_mm: 4`,
  once per end. Its volume is area × the gap-to-gap centre-line length.
- **Pierce point on a short side** ("the pierce point is the middle of a
  shorter side") is `pierce_point: "bottom_mid"` (or "top_mid"), with
  `rotation_deg` to put the profile on the drawing's side.
- **Drawing views:** `create_drawing_view` with `view_type: "isometric"` places
  an isometric view (no separate `orientation` needed).
- **Restart after an upgrade.** New tools appear only after the MCP host
  restarts the server. If a tool the docs name is missing, the server is
  older than the install.

## Surfacing

Surface bodies have area but no volume. Their sketches may be **open** (an
arc, a line, a spline). Name sketches and curves as the tree shows them.

- **Curves in space:** `create_3d_sketch`, then `add_spline` with `x`, `y`,
  `z` points (mm; `closed: true` joins the ends), `add_3d_line` or
  `add_3d_arc`, then `exit_sketch`. Or build a feature curve:
  `create_curve_through_points`, `create_projected_curve` (sketch on a
  crossing sketch, or onto faces), `create_composite_curve` (pieces that meet
  end to end), `create_helix` (a circle sketch; give two of height, pitch,
  revolutions).
- **Surfaces:** `create_extruded_surface`, `create_revolved_surface` (needs a
  centerline), `create_planar_surface` (a closed flat sketch, or a loop of
  edges picked by points), `create_swept_surface` (profile + path; guide
  curves or model edges as guides, and `orientation`),
  `create_lofted_surface` (profiles in order), `create_boundary_surface`
  (curves in direction 1, optional crossing curves in direction 2; a curve
  is a sketch name or a model edge by a point), `create_ruled_surface`
  (a band from model edges; tapered to a vector, with a plane and an angle,
  makes a draft flange, `flip` sends it the other way).
- Boundary-surface end conditions (tangency or curvature to a face, a draft
  from a plane, tangent lengths) cannot be set through the API. When a task
  needs them, build the surface with none, then say the condition has to be
  set in SOLIDWORKS; do not report the unconditioned area as the answer.
- Every surface tool returns the new surface body with its area (mm²) and
  open-edge count. Check the area against a hand calculation (an arc of
  radius r extruded d has area π·r·d). `list_surface_bodies` lists them all;
  a body with no open edges is closed.
- **Edit surfaces:** `knit_surfaces` (with `create_solid` when they close a
  volume), `create_filled_surface` (patch a loop of edges with contact;
  tangent or curvature control and optimize surface cannot be set through
  the API and must be set in SOLIDWORKS), `delete_hole` (close a hole so no trace is left, even
  across a face seam, where `untrim_surface` fails),
  `thicken_surface` (`side1`, `side2`, `both`, or `fill_volume` for a closed
  body), `trim_surface` (`trim_tool` or `mutual_surfaces`, plus a point on
  each piece to keep, or to remove with `keep_pieces` false),
  `untrim_surface` (`internal` closes holes; outer edges need a
  `distance_pct`), `extend_surface`, `offset_surface`.
- **Faces and fillets:** `move_face` (offset, translate or rotate faces of
  a solid or surface), `delete_face` (delete-and-patch removes a fillet),
  `add_surface_fillet` (edges of one surface body, or a face fillet between
  two face sets, with a side point in the corner you want; a profile:
  curvature continuous or conic), `cut_with_surface` (a surface or
  plane cuts the solids), `mirror_surface` (with `knit` a half shell
  mirrored on its seam becomes one body).
- **Read the geometry:** `list_faces` covers surface bodies too (each face
  names its body, solid or surface, and has its own area);
  `list_edges` gives each edge's ends, midpoint, true length and whether it
  is open. `get_sketch_geometry` reads a given sketch (spline fit points,
  arc centres, ellipse axes, which lines are construction lines) so curves
  can be rebuilt from it. `measure_cavity_volume` gives the volume inside a
  shelled part below a fill level (and the air above it). A shape given only as a picture in a sketch:
  `trace_sketch_picture`, then `add_spline` through its sketch points in a
  sketch on the same plane; check the traced ends against known edges.
- A swept wall with a one-line profile: draw the line in a 2D sketch on a
  plane, not in a 3D sketch, or the sweep can stop short. Check the new
  area against a hand calculation.
- A face fillet between two separate surfaces may build nothing: knit them,
  then fillet the shared edge by a point on it.
- `create_planar_surface` can't close a loop of edges with a sketch line.
  When openings share a missing edge (a bottom and a back), make oversized
  planar or extruded caps, then `trim_surface` with `mutual_surfaces` and a
  point inside each piece to keep; the result is one closed body for
  `thicken_surface` with `fill_volume`.
- Before knitting into a solid or filling a volume, check
  `list_surface_bodies`: the set must have no open edges.
- Faces and edges are picked by a point **on** them in mm (within 0.01 mm);
  find points with `list_faces`.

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

## Simulation (linear static, frequency, buckling, thermal, flow)

To answer "how far does it move / will it hold" on a part:

1. `list_faces` to find the faces from the description (bolt holes =
   `internal` cylinders in a group; a ring-shaped end face = a plane with
   `loop_count` 2).
2. `create_study`, then `set_study_material` if the part has no material or
   the problem names one.
3. `add_fixture` and `add_load` with those `face_id`s. Loads are N (force,
   total over the faces), MPa (pressure) or N·m (torque); `normal` pushes
   into the face.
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

### Frames (weldments): beams and trusses

For the deflection or stress of a frame built with `add_structural_member`:

1. Beam ends cannot be fixed or point-loaded. Extrude a small block where
   each support or point load is (sketch on a plane through the member end,
   `create_extrusion` with `merge_result: false`), touching the end.
2. `create_study`, then `set_study_beams`: members become beams, blocks stay
   solid. Cables and pin-ended rods: `element: "truss"` on those members,
   only if both ends meet other members; a truss end does not connect to a
   block (the solve never finishes), so keep such a member a beam.
3. `add_fixture` / point `add_load` on the blocks' faces (a face on a beam is
   refused). A distributed load: `add_load` with `beams` and `per_length:
   true` (N/m; the reply gives the newtons applied). Self-weight:
   `add_gravity`.
4. `run_study`, then `get_study_results`: report `beam_stress_mpa`
   (`worst_case`), not von Mises (which covers only the blocks). Check against
   beam theory (cantilever: F L^3 / 3 E I, stress M c / I).

### Natural frequencies and buckling

1. `create_study` with `study_type: "frequency"` (natural frequencies) or
   `"buckling"` (the load at which it buckles), and `modes` if asked for a
   number of modes. Material and fixtures as for a static study; frames as
   above.
2. Frequency: no load needed. A load is optional and pre-stresses the part
   (compression lowers the frequencies) - add one only when the problem says
   the part is loaded. Buckling: add the load the problem gives.
3. `run_study`, then `get_study_results`: frequency `modes[].frequency_hz`
   (mode 1 first); buckling `critical_load_factor` - the buckling load is the
   applied load times it. A null factor with negative ones means it buckles
   only if the load is reversed.
4. Check by hand: cantilever f1 = 1.875^2 / (2 pi) sqrt(E I / (rho A L^4));
   fixed-free column P_cr = pi^2 E I / (4 L^2), so factor = P_cr / P.

### Assemblies: contacts, bolts and pins

1. `create_study` with the assembly active. Every face is then
   `{"component": "Plate-1", "point_mm": [x, y, z]}`, the point in that
   part's own coordinates: `list_faces` with `component` lists them.
   `set_study_material` with `component` for each part that differs.
2. Touching parts are bonded. Where they may separate or slide, add
   `add_contact_set` (`no_penetration`; `free` ignores the contact).
3. Fasteners: `add_bolt_connector` with a point on each hole's rim (head
   side, nut side) and `shank_diameter_mm`; it needs a no-penetration
   contact set between the two plates first. `add_pin_connector` takes the
   two hole walls (`keyed: true` if it cannot turn).
4. `add_fixture`, `add_load`, `run_study`, then `get_study_results`:
   `connector_forces` gives each bolt's or pin's `axial_n`, `shear_n`,
   `bending_n_m` and `torque_n_m`. Check them against equilibrium (moments
   about the pivot for a prying bolt; the load itself for a pin in shear).
5. If a solve fails right after an earlier failed one, run the study again.

### Setup controls: half models, torque, changes, finer mesh, values at a place

- **Half or quarter model:** `add_fixture` with `fixture_type: "symmetry"` on
  each planar cut face, and only that part's share of the load.
- **Torque on a shaft:** `add_load` with `load_type: "torque"` (N·m) on its
  cylindrical faces; a reference axis is created through them (or give
  `axis`, required on an assembly). Spread over a whole cylinder, the torque
  is distributed along it: put it on a short collar or end face's cylinder
  when the problem applies it at one place.
- **A pin pressing on a hole:** there is no bearing load; put a force on the
  half of the hole the pin bears on (split the face first).
- **Change a setup:** `list_study_setup` names every item; `remove_study_item`
  deletes one by that name, then add its replacement. Results already solved
  are then stale: `run_study` again.
- **Peak stress at a hole or fillet:** `add_mesh_control` with an
  `element_size_mm` below the global size (`mesh_study` reports it), then
  `mesh_study` again before `run_study`.
- **A value at a place:** `probe_study_results` with points on the model
  (mid-span, a hole's edge, a shaft's surface); values are at the nearest node
  (`distance_mm`). Probe away from fixtures and sharp corners. On an assembly,
  `get_study_results` adds `component_stress` per component.

Details, units and limits: [references/simulation.md](references/simulation.md).

## What doesn't work yet

- Every tool has a support level, in its tags (`level:stable`, `level:beta`,
  `level:experimental`, `level:planned`). A beta tool works but has a known
  gap, and an experimental one hasn't been checked on real SolidWorks: their
  description opens with "Beta: ..." or "Experimental: ...", and a successful
  result carries the same sentence as `warning`. Read it, and check the
  result (`verify_model`, `list_features`) before building on it.
- 29 tools are planned: registered but unimplemented ("Not available yet",
  `not_supported`). Use the tool their description names instead.
- Some tools ignore some of their inputs, and a few behave in ways you must
  work around. The list, with the workaround for each:
  [references/errors-and-limits.md](references/errors-and-limits.md).

## When to write VBA instead

Only when no tool does the job (an option a tool doesn't expose):
[references/vba-fallback.md](references/vba-fallback.md). The `generate_vba_*`
tools return macro text for the user to run; they don't change the model.
