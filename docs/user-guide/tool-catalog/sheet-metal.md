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
meet at a corner, such as the three that close the end of a channel, need
`one_feature: true`: SOLIDWORKS then puts every edge in one Edge-Flange feature
and mitres the corners, leaving `gap_mm` between them. Without it each edge
gets its own feature and flanges that meet overlap.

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

**Sample call:**

```json
{"edge_points_mm": [[0, 20, 0]], "length_mm": 15}
```

---

### `add_hem`

Fold a hem over straight edges. `open` and `closed` hems take `length_mm` (an open hem also `gap_mm`); `tear_drop` and `rolled` take `radius_mm` and `angle_deg`. An `outside` hem can build nothing on a plain edge; the default is `inside`.

**Sample call:**

```json
{"edge_points_mm": [[0, -20, 0]], "hem_type": "closed", "length_mm": 6}
```
