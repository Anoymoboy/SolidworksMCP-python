# Sheet Metal Tools

Build sheet metal parts: a base flange from a sketch or a solid part converted, edge flanges and hems on its edges, closed corners between flanges, sketched bends and jogs, bends unfolded and folded as features (to cut across them), forming tools placed and patterned, the gauge read back, and the part flattened or folded. Export the flat blank with [`export_flat_pattern`](engineering-data.md#export_flat_pattern).

> **Prerequisite:** An active Part document. Inputs are in millimetres and degrees.

**Total tools in this category: 19**

A typical order: sketch a closed rectangle (or an open L/U profile) → `create_base_flange` → `add_edge_flange` / `add_hem` → `get_sheet_metal_parameters` → `set_sheet_metal_flat` or `export_flat_pattern`.

## Sheet metal benchmark topic coverage

The 18 topics of the sheet metal benchmark, the tools that cover them and the
live test (in `tests/live/`, run on SOLIDWORKS 2025) that proves each one.
Checked 2026-11-14: all 59 sheet metal live tests pass, one per process.

| Topic | Tools | Live test |
|---|---|---|
| Linear edge flange | `add_edge_flange` (offsets, length reference, angle), `edit_flange_profile` | `test_live_sw_sheet_metal.py::test_edge_flange_hem_and_flat_state`, `::test_flange_length_reference`; `test_live_sw_sheet_metal_flange_edits.py` |
| Curved edge flange | none: no flange along a curved edge builds through the API (COM pitfall #46) | `test_live_sw_sheet_metal_folds.py::test_a_curved_edge_is_refused_with_the_reason` |
| Miter flange | `add_miter_flange` | `test_live_sw_sheet_metal.py::test_channel_ends_closed_by_miter_flanges`, `::test_sheet_metal_benchmark_q1_mass_through_the_tools` |
| Hem | `add_hem` | `test_live_sw_sheet_metal.py::test_edge_flange_hem_and_flat_state` |
| Hem improvements (width, mitre gap) | `add_hem` `inset_start_mm` / `inset_end_mm` / `miter_gap_mm` | `test_live_sw_sheet_metal_hems.py::test_sheet_metal_benchmark_q6_hems_inset_2_mm`, `::test_hem_miter_gap_where_two_hems_meet` |
| Jog | `add_jog` | `test_live_sw_sheet_metal_features.py::test_jog_steps_by_its_outside_offset` |
| Sketched bend | `add_sketched_bend` | `test_live_sw_sheet_metal_features.py::test_sketched_bend_folds_a_plate_in_two` |
| Closed corner | `add_closed_corner` | `test_live_sw_sheet_metal_features.py::test_underlap_corner_stops_short_of_the_neighbour`, `::test_overlap_corner_covers_the_neighbour` |
| Unfold and Fold | `add_unfold`, `add_fold` | `test_live_sw_sheet_metal_folds.py::test_unfold_cut_across_the_bend_and_fold` |
| Forming tool | `insert_forming_tool`, `pattern_forming_tool` | `test_live_sw_sheet_metal_forming.py::test_a_louver_on_a_plate_still_flattens`, `::test_a_row_of_three_louvers_each_way` |
| Convert to sheet metal | `convert_to_sheet_metal` | `test_live_sw_sheet_metal_convert.py::test_a_shelled_box_becomes_sheet_metal_and_flattens`, `::test_overlap_and_underlap_rip_corners` |
| Flatten | `set_sheet_metal_flat`, `check_flat_pattern`, `export_flat_pattern` | `test_live_sw_sheet_metal.py::test_edge_flange_hem_and_flat_state`; `test_live_sw_sheet_metal_gauge_flat.py::test_a_flat_with_overlapping_flanges_is_reported`, `::test_a_part_built_by_the_tools_exports_its_flat_as_dxf` |
| Cut list properties | `get_cut_list_properties` | `test_live_sw_sheet_metal.py::test_sheet_metal_benchmark_q5_bounding_box_area` |
| K-factor | `create_base_flange`, `set_sheet_metal_bend_parameters`, `set_bend_radius` | `test_live_sw_sheet_metal.py::test_bend_calculation_sets_the_flat_length[k_factor]`; `test_live_sw_sheet_metal_flange_edits.py::test_one_flange_at_r5_flattens_to_the_hand_calculation` |
| Bend allowance | `create_base_flange`, `set_sheet_metal_bend_parameters` | `test_live_sw_sheet_metal.py::test_bend_calculation_sets_the_flat_length[bend_allowance]` |
| Bend deduction | `create_base_flange`, `set_sheet_metal_bend_parameters` | `test_live_sw_sheet_metal.py::test_bend_calculation_sets_the_flat_length[bend_deduction]`, `::test_change_the_bend_calculation_then_add_a_flange` |
| Gauge tables | `create_base_flange` (`gauge`), `apply_gauge_table` | `test_live_sw_sheet_metal.py::test_gauge_table`; `test_live_sw_sheet_metal_gauge_flat.py::test_gauge_14_on_an_existing_3_mm_bracket` |
| Bending calculation options | `bend_calculation` (incl. `bend_table`), `set_sheet_metal_bend_parameters`, `set_bend_radius` | `test_live_sw_sheet_metal.py::test_bend_table`, `::test_change_the_bend_calculation_then_add_a_flange` |

---

### `create_base_flange`

Turn a sketch into a sheet metal part: the first feature of every sheet metal part. A closed profile gives a flat plate; an open profile is bent at its corners and extruded to `depth_mm`.

**Parameters:**

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `sketch_name` | `str` | ✅ | | The profile sketch, e.g. `Sketch1` |
| `thickness_mm` | `float` | ✅ without a gauge | | Sheet thickness; left out with a gauge |
| `bend_radius_mm` | `float` | ✅ without a gauge | | Default inside bend radius; with a gauge, one of its radii (default the table's first) |
| `bend_calculation` | `str` | | `k_factor` | `k_factor`, `bend_allowance`, `bend_deduction` or `bend_table` |
| `k_factor` | `float` | | gauge's, else `0.5` | K-factor (0–1), for `k_factor` |
| `bend_allowance_mm` | `float` | for `bend_allowance` | | Bend allowance: the bend's arc length in the flat |
| `bend_deduction_mm` | `float` | for `bend_deduction` | | Bend deduction: outer legs' total minus the flat length, per bend |
| `bend_table_path` | `str` | for `bend_table` | | A `.btl` (or `.xls`/`.xlsx`) bend table |
| `gauge_table_path` | `str` | with `gauge` | | A sheet metal gauge table (`.xlsx`) |
| `gauge` | `str` | with `gauge_table_path` | | Gauge in that table, e.g. `Gauge 14`; it sets the thickness |
| `depth_mm` | `float` | | | Extrusion depth; required for an open profile |
| `reverse_thickness` | `bool` | | `false` | Add the thickness on the other side |

Give only the value that goes with `bend_calculation`; any other is an error. Flanges, hems and miter flanges added later use the same calculation. A gauge the table does not list is an error naming the gauges it does. SOLIDWORKS ships sample tables in `<install>\lang\english\Sheet Metal Gauge Tables` and `...\Sheetmetal Bend Tables`.

How each calculation sets the flat length of one 90° bend with outer legs A and B, thickness t and radius r:

| `bend_calculation` | Flat length |
|---|---|
| `k_factor` | (A − (r + t)) + (B − (r + t)) + π/2 · (r + K·t) |
| `bend_allowance` | (A − (r + t)) + (B − (r + t)) + BA |
| `bend_deduction` | A + B − BD |

Checked live on SOLIDWORKS 2025 with a 50 × 30 mm L, 2 mm, R2: K 0.4 gives 76.40 mm, BA 3.0 gives 75.00 mm, and BD 3.5 gives 76.50 mm.

**Sample calls:**

```json
{"sketch_name": "Sketch1", "thickness_mm": 2, "bend_radius_mm": 2}
```

```json
{"sketch_name": "Sketch1", "thickness_mm": 2, "bend_radius_mm": 2, "depth_mm": 20,
 "bend_calculation": "bend_deduction", "bend_deduction_mm": 3.5}
```

```json
{"sketch_name": "Sketch1", "depth_mm": 20,
 "gauge_table_path": "C:\\Program Files\\SOLIDWORKS Corp\\SOLIDWORKS\\lang\\english\\Sheet Metal Gauge Tables\\sample table - aluminum - metric units.xlsx",
 "gauge": "Gauge 14"}
```

---

### `get_sheet_metal_parameters`

Report the active part's thickness, bend radius, bend calculation (`bend_allowance_type` and its value: `k_factor`, `bend_allowance_mm`, `bend_deduction_mm` or `bend_table_path`), its gauge table and gauge, whether it is flattened, and its bend count. Read-only; a part with no sheet metal is an error.

**Sample call:**

```json
{}
```

---

### `set_sheet_metal_bend_parameters`

Change a sheet metal part's bend calculation. Every existing bend and every flange added later takes it, so the flat length changes; thickness, radius and gauge stay. A flattened part is folded first. Returns `bends_changed`, `folded_first` and the new `parameters`.

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `bend_calculation` | `str` | | `k_factor` | `k_factor`, `bend_allowance`, `bend_deduction` or `bend_table` |
| `k_factor` | `float` | | `0.5` | K-factor (0–1) |
| `bend_allowance_mm` | `float` | for `bend_allowance` | | Bend allowance |
| `bend_deduction_mm` | `float` | for `bend_deduction` | | Bend deduction |
| `bend_table_path` | `str` | for `bend_table` | | Bend table file |

**Sample call:**

```json
{"bend_calculation": "bend_deduction", "bend_deduction_mm": 3.5}
```

---

### `set_sheet_metal_flat`

Flatten the part to see its blank, or fold it back (toggles the Flat-Pattern feature). Asking for the current state changes nothing.

**Sample call:**

```json
{"flat": true}
```

---

### `add_edge_flange`

Bend a flange up from straight edges, one flange per edge point. Flanges that
meet at a corner need `one_feature: true`: SOLIDWORKS then puts every edge in
one Edge-Flange feature and mitres the corners, leaving `gap_mm` between them.
Without it each edge gets its own feature and flanges that meet overlap. The
mitre extends the flanges over any bends between the edges, so to close the end
of a channel or box use [`add_miter_flange`](#add_miter_flange) instead.

**Parameters:**

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `edge_points_mm` | `List[List[float]]` | ✅ | | `[x, y, z]` on each straight edge, in mm. A curved edge is refused: no flange along one can be built through SOLIDWORKS' API (COM pitfall #46) |
| `length_mm` | `float` | ✅ | | Flange length |
| `angle_deg` | `float` | | `90` | Flange angle |
| `length_reference` | `str` | | `outer_virtual_sharp` | `outer_virtual_sharp`, `inner_virtual_sharp` or `tangent_bend` |
| `position` | `str` | | `material_inside` | `material_inside`, `material_outside` or `bend_outside` |
| `bend_radius_mm` | `float` | | part default | Bend radius override |
| `one_feature` | `bool` | | `false` | Put every edge in one feature, mitring the corners where flanges meet |
| `gap_mm` | `float` | | SOLIDWORKS default | Gap between mitred flanges of one feature |
| `trim_side_bends` | `bool` | | SOLIDWORKS default | Turn "Trim side bends" on or off |
| `start_offset_mm` | `float` | | none | Stop each flange this far from its edge's start: the end with the lower coordinate along the edge. Separate flanges only |
| `end_offset_mm` | `float` | | none | Stop each flange this far from its edge's other end |

With offsets the reply also has `profiles`: each flange's edge (`edge_mm`,
start first) and outline (`profile_mm`, `[u, v]` from the edge's start). A 40
mm flange on a 100 mm edge with offsets 10 and 20 is 70 mm wide.

### `add_miter_flange`

Run one flange along a chain of edges, bends included: the way to close the end
of a channel or a box. The profile line is sketched on a plane perpendicular to
the first edge, through the end of that edge where the profile starts, and swept
along every edge given, mitred at the corners with `gap_mm` between.

**Parameters:**

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `edge_points_mm` | `List[List[float]]` | ✅ | | `[x, y, z]` on each edge of the chain, in order, bend arcs included |
| `profile_mm` | `List[List[float]]` | ✅ | | Start (an end of the first edge) and end of the profile line; its length is the flange length |
| `gap_mm` | `float` | | `0.1` | Rip gap at the corners |
| `trim_side_bends` | `bool` | | `false` | Turn "Trim side bends" on |
| `position` | `str` | | `material_inside` | `material_inside`, `material_outside` or `bend_outside` |
| `bend_radius_mm` | `float` | | part default | Bend radius override |

**Example:** close one end of a 50 × 100 × 50 mm channel (web on x = 0, open
towards +x, 180 long along z) with a 15 mm flange folding inwards:

```json
{
  "edge_points_mm": [[25, 0, 0], [0.644, 0.644, 0], [0, 50, 0], [0.644, 99.356, 0], [25, 100, 0]],
  "profile_mm": [[50, 0, 0], [50, 15, 0]],
  "gap_mm": 0.5,
  "trim_side_bends": true
}
```

The points are the bottom flange's outer edge, the outer bend arc, the web, the
other bend arc and the top flange; the profile starts at the open end of the
bottom flange. This is the end frame of the sheet metal benchmark sample part whose mass
(125.60 g in 1060 Alloy) the live tests check.

**Sample call:**

```json
{"edge_points_mm": [[0, 20, 0]], "length_mm": 15}
```

---

### `add_hem`

Fold a hem over straight edges. `open` and `closed` hems take `length_mm` (an open hem also `gap_mm`); `tear_drop` and `rolled` take `radius_mm` and `angle_deg`. `length_mm` is the overall depth from the fold. The default `inside` keeps the fold within the edge (the edge's material folds over); `outside` puts the fold beyond the edge.

`inset_start_mm` and `inset_end_mm` stop the hem short of its edge's ends
(SOLIDWORKS' "Edit hem width"). The start is the end with the lower coordinate
along the edge (lower x for an edge along x). SOLIDWORKS' hem has no offsets, so
the tool splits the edge's thin end face with a split line at each inset and
hems the middle edge: the tree gets a sketch and a Split Line per edge before
the Hem, and `width_route` is `split_line` (`full_edge` without insets).
`miter_gap_mm` sets the gap where hems on adjacent edges of one call meet.

**Returns:** `features`, `width_route`, `miter_gap_mm`, with insets also `inset_start_mm`, `inset_end_mm` and `hem_edges_mm` (each hemmed edge's ends, start first), plus `volume_before_mm3`, `volume_after_mm3`, `bend_count`, `folded_first`.

**Sample call:**

```json
{"edge_points_mm": [[0, -20, 0]], "hem_type": "closed", "length_mm": 6}
```

**Inset sample:** sheet metal benchmark Q6's open hems, 2 mm short of each end:

```json
{"edge_points_mm": [[18, 55, 1.2]], "hem_type": "open", "length_mm": 10,
 "gap_mm": 1, "inset_start_mm": 2, "inset_end_mm": 2}
```

The hem runs 20.354 to 89.646 mm of the 18.354 to 91.646 mm edge, and the
part weighs the answer key's 138.13 g.

---

### `add_closed_corner`

Close the open corner where two flanges meet by extending the end face of one
of them. Give a point on the end face of each flange to extend: the thin face
at its end that looks at the neighbouring flange. The flanges must be separate
features (one `add_edge_flange` call per edge); SOLIDWORKS builds no corner on
a one-feature mitred flange.

- `underlap`: the extended face stops `gap_mm` short of the neighbour's inner
  face; the neighbour is unchanged.
- `overlap` (default, as in SOLIDWORKS): the extended face runs flush with the neighbour's outer face and
  the neighbour is trimmed back to `gap_mm` from it.
- `butt`: both flanges change, the neighbour is trimmed and the
  extended face stops short, so the part can lose volume.

The bend regions are rebuilt too, so the volume change is not simply the
extended area times the thickness. The tool reads the corner's settings back
from SOLIDWORKS.

**Parameters:**

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `face_points_mm` | `List[List[float]]` | ✅ | | `[x, y, z]` on each flange end face to extend, in mm |
| `corner_type` | `str` | | `overlap` | `butt`, `overlap` or `underlap` |
| `gap_mm` | `float` | | `0.1` | Gap left between the faces |
| `overlap_ratio` | `float` | | SOLIDWORKS default | Overlap/underlap ratio, more than 0 and at most 1 (overlap and underlap only) |
| `open_bend_region` | `bool` | | `false` | Leave the bend region open |

**Sample call:** a 60 × 40 × 2 mm plate with 20 mm flanges on its y = +20 and
x = +30 edges leaves an open corner; the x = +30 flange ends at y = 16:

```json
{"face_points_mm": [[29, 16, 10]], "corner_type": "underlap", "gap_mm": 0.1}
```

---

### `add_sketched_bend`

Bend a flat face along a line, e.g. fold a plate in two. The line is sketched
on the face for you (give it in model mm, across the face); the side holding
`fixed_point_mm` stays put. `flip_direction: false` bends towards the side the
face looks at (up from a top face). The volume does not change.

**Parameters:**

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `face_point_mm` | `List[float]` | ✅ | | `[x, y, z]` on the flat face to bend |
| `line_mm` | `List[List[float]]` | ✅ | | Start and end of the bend line, on that face |
| `fixed_point_mm` | `List[float]` | ✅ | | A point on the same face, on the side that stays put |
| `angle_deg` | `float` | | `90` | Bend angle |
| `position` | `str` | | `bend_centerline` | `bend_centerline` (the line is the middle of the flat bend region), `material_inside` (the bent leg's outer face on the line), `material_outside` (its inner face on the line) or `bend_outside` (the bend starts at the line) |
| `bend_radius_mm` | `float` | | part default | Bend radius override |
| `flip_direction` | `bool` | | `false` | Bend the other way |

**Sample call:** bend a 100 × 40 × 2 mm plate (top face z = 0) up at x = 0:

```json
{"face_point_mm": [0, 0, 0], "line_mm": [[0, -20, 0], [0, 20, 0]], "fixed_point_mm": [-25, 0, 0]}
```

---

### `add_jog`

Put a Z-shaped step of `offset_mm` in a flat face along a line. SOLIDWORKS' Jog
feature cannot be built through its API, so the jog is two Sketched Bend
features: the first on `line_mm`, the second placed from the part's bend
calculation so the step comes out exactly. The part must use a K-factor, bend
allowance or bend deduction (not a bend table). The offset must leave room for
both bends: at 90° at least 2 × radius + thickness (outside offset).

**Parameters:**

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `face_point_mm` | `List[float]` | ✅ | | `[x, y, z]` on the flat face to jog |
| `line_mm` | `List[List[float]]` | ✅ | | The first bend line, on that face |
| `fixed_point_mm` | `List[float]` | ✅ | | A point on the side that stays put |
| `offset_mm` | `float` | ✅ | | Jog height |
| `offset_reference` | `str` | | `outside` | `outside` (lower face to lower face), `inside` (between the facing faces) or `overall` (across both thicknesses) |
| `position` | `str` | | `material_inside` | As `add_sketched_bend`, for both bends |
| `angle_deg` | `float` | | `90` | Jog angle, at most 90 |
| `bend_radius_mm` | `float` | | part default | Bend radius override |
| `flip_direction` | `bool` | | `false` | Jog the other way |

The result adds `route` (`two_sketched_bends`), `line_spacing_mm` and
`second_line_mm` (where the second bend went).

**Sample call:** a 10 mm jog in the same plate at x = 0:

```json
{"face_point_mm": [0, 0, 0], "line_mm": [[0, -20, 0], [0, 20, 0]], "fixed_point_mm": [-25, 0, 0], "offset_mm": 10}
```

---

### `add_unfold`

Unfold some or all bends as an Unfold feature, so a cut can cross a bend
while it is flat. Features added after it are built on the flat state;
`add_fold` folds the bends back and the cut follows them. For the whole flat
pattern use `set_sheet_metal_flat` instead.

**Parameters:**

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `fixed_face_point_mm` | `List[float]` | ✅ | | `[x, y, z]` on the flat face that stays put |
| `bend_points_mm` | `List[List[float]]` | | every bend | A point on each bend's curved face |

**Returns:** `features`, `bends` (the bend feature names, e.g. `BaseBend1`, which `add_fold` takes), `body_box_mm`, `volume_before_mm3`, `volume_after_mm3`, `bend_count`, `folded_first`.

**Sample call:** an L channel (a 100 mm leg along x, a 50 mm leg up y, 2 mm, R2, K 0.5, 60 mm deep) unfolded about its long leg:

```json
{"fixed_face_point_mm": [50, 2, 30], "bend_points_mm": [[98.83, 1.17, 30]]}
```

The body box becomes 146.712 × 2 × 60 mm: 96 + BA + 46, BA = (π/2)(2 + 0.5 × 2) = 4.712.

---

### `add_fold`

Fold bends unfolded by `add_unfold` back as a Fold feature. Cuts made while
the bends were flat fold with them.

**Parameters:**

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `fixed_face_point_mm` | `List[float]` | ✅ | | `[x, y, z]` on the flat face that stays put, usually the unfold's |
| `bend_names` | `List[str]` | | the newest Unfold's bends | Bend feature names |

**Returns:** as `add_unfold`.

**Example:** after the unfold above, a 25 × 20 mm slot cut through the flat bend region and `add_fold` with the same fixed face: the L is 100 × 50 × 60 mm again, the slot runs across its bend, and the volume is 1000 mm³ less.

---

### `convert_to_sheet_metal`

Convert the active part's solid body, such as a shelled box, to sheet metal.
Give a point on the flat face that stays put and a point on each of its edges
to bend along. SOLIDWORKS finds the rips itself; they are not given. The part
must not be sheet metal yet.

**Parameters:**

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `fixed_face_point_mm` | `List[float]` | ✅ | | `[x, y, z]` on the flat face that stays put |
| `thickness_mm` | `float` | ✅ | | Sheet thickness |
| `bend_radius_mm` | `float` | ✅ | | Bend radius |
| `bend_edge_points_mm` | `List[List[float]]` | ✅ | | A point on each edge of the fixed face to bend along |
| `reverse_thickness` | `bool` | | `false` | Put the sheet outside the solid's faces; inside keeps the outside size |
| `rip_gap_mm` | `float` | | `0.1` | Gap at each rip |
| `corner_type` | `str` | | `open_butt` | `open_butt`, `overlap` or `underlap` |
| `overlap_ratio` | `float` | | `0.5` | For `overlap` and `underlap`: the share of the thickness the wall covers |

**Returns:** `features` (`Sheet-Metal`, `Convert-Solid`), `bends`, `bend_count`, `thickness_mm`, `bend_radius_mm`, `corner_type`, `body_box_mm`, `volume_before_mm3`, `volume_after_mm3`.

**Sample call:** a 100 × 60 × 40 mm box with 1.5 mm walls, open underneath (top face at y = 40):

```json
{"fixed_face_point_mm": [0, 40, 0], "thickness_mm": 1.5, "bend_radius_mm": 1.5,
 "bend_edge_points_mm": [[0, 40, 30], [0, 40, -30], [50, 40, 0], [-50, 40, 0]]}
```

Four bends; the box keeps its 100 × 40 × 60 size. Flattened, it is
175.068 × 135.068 mm: 94 + 2 (BA + 37) and 54 + 2 (BA + 37), with
BA = (π/2)(1.5 + 0.5 × 1.5) = 3.534.

---

### `insert_forming_tool`

Place a forming tool (louver, dimple, rib, lance, emboss...) on a face of a
sheet metal part, centred at a point. `tool` is a name from the installed
Design Library's `forming tools` folder or a path to any `.sldftp` part. The
face must be visible in the current view at the point: SOLIDWORKS takes the
tool's centre from where the face is picked.

**Parameters:**

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `tool` | `str` | ✅ | | A Design Library name (`louver`, `dimple`, `single rib`...) or a `.sldftp` path |
| `face_point_mm` | `List[float]` | ✅ | | `[x, y, z]` on the face: the tool's centre |
| `rotation_deg` | `float` | | `0` | Rotation about the face normal |
| `flip` | `bool` | | `false` | Form to the other side of the sheet |

**Returns:** `features`, `tool_path`, `rotation_deg`, `flip`, `body_count`, `volume_before_mm3`, `volume_after_mm3`, `bend_count`, `folded_first`. An unknown name lists the library's tools.

**Sample call:** the louver on a 150 × 80 × 2 mm plate whose top face is at y = 0:

```json
{"tool": "louver", "face_point_mm": [10, 0, 5]}
```

The louver forms below the plate and adds 213.81 mm³; the part stays one body
and still flattens.

---

### `pattern_forming_tool`

Repeat a form tool feature in a row: a linear pattern along a direction at a
spacing. A straight edge of the part must run along the direction; the row
goes the way the direction points.

**Parameters:**

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `feature_name` | `str` | ✅ | | The form tool feature, e.g. `louver1` |
| `direction` | `List[float]` | ✅ | | `[x, y, z]` direction of the row |
| `spacing_mm` | `float` | ✅ | | Distance between copies |
| `count` | `int` | ✅ | | Copies in the row, the original included (2 or more) |

**Returns:** `features` (the pattern), `route` (`linear_pattern`), `seed`, `count`, `spacing_mm`, `body_count`, `volume_before_mm3`, `volume_after_mm3`.

**Example:** `{"feature_name": "louver1", "direction": [-1, 0, 0], "spacing_mm": 30, "count": 3}`
adds two louvers 30 and 60 mm toward −x: exactly twice one louver's volume.

---

### `edit_flange_profile`

Reshape an existing edge flange: new offsets from its edge's ends, a new
length, a new outline, or a custom bend relief. The outline is given as
`[u, v]` points in mm: `u` along the edge from its start (the end with the
lower coordinate along it), `v` away from the edge; one side lies on the edge
(`v = 0`). The flange's profile is redrawn, so it no longer follows later
changes to its edge's length. A change that does not rebuild leaves the flange
as it was. Flanges built on several edges at once (`one_feature`) are refused.

**Parameters:**

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `feature_name` | `str` | ✅ | | The edge flange, e.g. `Edge-Flange1` |
| `start_offset_mm` | `float` | | | Distance from the edge's start to the flange |
| `end_offset_mm` | `float` | | | Distance from the edge's other end |
| `length_mm` | `float` | | | New flange length (its own length reference) |
| `profile_mm` | `List[List[float]]` | | | New outline; not with offsets or `length_mm` |
| `relief_type` | `str` | | | `rectangular`, `obround` or `tear` |
| `relief_width_mm` | `float` | | | Relief width (rectangular, obround) |
| `relief_depth_mm` | `float` | | | Relief depth (rectangular, obround) |

**Returns:** `features`, `length_mm`, `relief_type`, `relief_width_mm`, `relief_depth_mm`, `bend_radius_mm`, after an outline change `edge_mm`, `edge_length_mm` and `profile_mm`, plus `volume_before_mm3` and `volume_after_mm3`.

**Example:** a trapezoid on a 40 mm flange (38 mm tall in its sketch) along a 100 mm edge:

```json
{"feature_name": "Edge-Flange1", "profile_mm": [[0, 0], [100, 0], [85, 38], [15, 38]]}
```

---

### `set_bend_radius`

Give one edge flange its own bend radius and, optionally, its own bend
calculation (`k_factor`, `bend_allowance`, `bend_deduction` or `bend_table`
with its one value). The part's default radius and the other bends stay as
they are.

**Parameters:**

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `feature_name` | `str` | ✅ | | The edge flange |
| `radius_mm` | `float` | ✅ | | Its bend radius |
| `bend_calculation` | `str` | | keep | Its own calculation |
| `k_factor` / `bend_allowance_mm` / `bend_deduction_mm` / `bend_table_path` | | | | The calculation's one value |

**Returns:** `bend_radius_mm`, `bend_calculation`, `part_bend_radius_mm`, `volume_before_mm3`, `volume_after_mm3`.

**Example:** `{"feature_name": "Edge-Flange1", "radius_mm": 5, "bend_calculation": "k_factor", "k_factor": 0.5}`
on a 100 x 60 x 2 plate's 40 mm flange flattens it to 95.4248 mm, the hand
calculation 60 - 7 + π/2 × 6 + 40 - 7.

---

### `apply_gauge_table`

Apply a gauge table and gauge to a part that already exists: the Base-Flange
takes the gauge's thickness and radius and every bend the table's K-factor.
(`create_base_flange` takes a gauge when the part is made.) An unknown gauge,
or a radius the gauge does not list, is refused before anything changes.

When SOLIDWORKS lists an `.xls` table's gauges but cannot read their values
(it reads `.xls` through Excel; without a working Excel the part loses its
body), the tool reads the table itself, sets the thickness and radius on the
Base-Flange and says so with `route: "read_without_excel"`. `.xlsx` tables are
read with the standard library and `.xls` tables with `xlrd`, which the server
installs.

**Parameters:**

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `gauge_table_path` | `str` | ✅ | | Gauge table file; SOLIDWORKS' samples are in `<install>\lang\english\Sheet Metal Gauge Tables` |
| `gauge` | `str` | ✅ | | A gauge it lists, e.g. `Gauge 14` |
| `bend_radius_mm` | `float` | | table's | One of the gauge's radii |

**Returns:** `gauge`, `route` (`gauge_table` or `read_without_excel`), `thickness_mm`, `bend_radius_mm`, `k_factor`, `bends_changed`, `body_count`, `volume_before_mm3`, `volume_after_mm3`, `parameters`.

**Example:** Gauge 14 of the aluminium metric sample on a 3 mm bracket makes it
2 mm thick, R2, K 0.5:

```json
{"gauge_table_path": "C:\\Program Files\\SOLIDWORKS Corp\\SOLIDWORKS\\lang\\english\\Sheet Metal Gauge Tables\\sample table - aluminum - metric units.xlsx", "gauge": "Gauge 14", "bend_radius_mm": 2}
```

---

### `check_flat_pattern`

Flatten the part and check its blank: the flat's size along each axis and
whether its outline overlaps itself. SOLIDWORKS flattens a part whose flanges
unfold onto each other without a warning (one body, the same volume); the
check finds the crossing in the flat face's outline and names the features
on each side. The part is folded again afterwards. No parameters.

**Returns:** `flat_extents_mm` (x, y, z), `flat_box_mm`, `overlaps`, `crossings`, `overlapping_features`, `was_flat`, `folded`, `volume_mm3`.

**Example:** an L-shaped plate with 40 mm flanges on both inner edges of its
notch reports `overlaps: true` with `Edge-Flange1` and `Edge-Flange2`.

