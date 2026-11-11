# Sheet Metal Tools

Build sheet metal parts: a base flange from a sketch, edge flanges and hems on its edges, the gauge read back, and the part flattened or folded. Export the flat blank with [`export_flat_pattern`](engineering-data.md#export_flat_pattern).

> **Prerequisite:** An active Part document. Inputs are in millimetres and degrees.

**Total tools in this category: 5**

A typical order: sketch a closed rectangle (or an open L/U profile) → `create_base_flange` → `add_edge_flange` / `add_hem` → `get_sheet_metal_parameters` → `set_sheet_metal_flat` or `export_flat_pattern`.

---

### `create_base_flange`

Turn a sketch into a sheet metal part: the first feature of every sheet metal part. A closed profile gives a flat plate; an open profile is bent at its corners and extruded to `depth_mm`.

**Parameters:**

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `sketch_name` | `str` | ✅ | | The profile sketch, e.g. `Sketch1` |
| `thickness_mm` | `float` | ✅ | | Sheet thickness |
| `bend_radius_mm` | `float` | ✅ | | Default inside bend radius |
| `k_factor` | `float` | | `0.5` | K-factor of the bend allowance (0–1) |
| `depth_mm` | `float` | | | Extrusion depth; required for an open profile |
| `reverse_thickness` | `bool` | | `false` | Add the thickness on the other side |

**Sample call:**

```json
{"sketch_name": "Sketch1", "thickness_mm": 2, "bend_radius_mm": 2}
```

---

### `get_sheet_metal_parameters`

Report the active part's thickness, bend radius, bend-allowance type and K-factor, whether it is flattened, and its bend count. Read-only; a part with no sheet metal is an error.

**Sample call:**

```json
{}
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
| `edge_points_mm` | `List[List[float]]` | ✅ | | `[x, y, z]` on each straight edge, in mm |
| `length_mm` | `float` | ✅ | | Flange length |
| `angle_deg` | `float` | | `90` | Flange angle |
| `length_reference` | `str` | | `outer_virtual_sharp` | `outer_virtual_sharp`, `inner_virtual_sharp` or `tangent_bend` |
| `position` | `str` | | `material_inside` | `material_inside`, `material_outside` or `bend_outside` |
| `bend_radius_mm` | `float` | | part default | Bend radius override |
| `one_feature` | `bool` | | `false` | Put every edge in one feature, mitring the corners where flanges meet |
| `gap_mm` | `float` | | SOLIDWORKS default | Gap between mitred flanges of one feature |
| `trim_side_bends` | `bool` | | SOLIDWORKS default | Turn "Trim side bends" on or off |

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

Fold a hem over straight edges. `open` and `closed` hems take `length_mm` (an open hem also `gap_mm`); `tear_drop` and `rolled` take `radius_mm` and `angle_deg`. `length_mm` is the overall depth from the fold. The default `inside` keeps the fold within the edge (the edge's material folds over); `outside` puts the fold beyond the edge. A hem always runs the full length of its edge: SOLIDWORKS' "Edit hem width" has no API equivalent yet.

**Sample call:**

```json
{"edge_points_mm": [[0, -20, 0]], "hem_type": "closed", "length_mm": 6}
```
