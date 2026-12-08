# Engineering Data Tools

Read and edit the data drawings, BOMs and analyses are built from: every model dimension by name, measurements between faces, edges and vertices, rays cast at a part, materials (custom ones created and deleted too), library appearances, custom properties, and sheet-metal flat patterns.

> **Prerequisite:** An active Part (or Assembly, for dimensions and measuring) document.

**Total tools in this category: 21**

---

### `list_model_dimensions`

List every dimension in the active part or assembly with its full name and value.

**Prerequisite:** SolidWorks running

**Sample call:**

```json
{}
```

---

### `measure_entities`

Measure faces, edges or vertices of the active model with SolidWorks' Measure tool.

**Prerequisite:** SolidWorks running

**Parameters:**

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `entities` | `List[str]` | ✅ | `` | One or two entities to measure. Each is 'face:x,y,z' (a point inside the face), 'edge:x,y,z', 'vertex:x,y,z', a bare 'x,y,z' (nearest edge) or a topology name like 'Edge<1>'. Coordinates are in metres. One face gives area/perimeter; one edge gives length/radius; two entities give distance and angle. |

**Sample call:**

```json
{
  "entities": []
}
```

---

### `cast_rays`

Cast rays at the active part's solid bodies: where a line through the model
meets it, how thick a wall is along a direction, whether a point is inside
the part, or which face sits at a spot. Each ray (`origin_mm`, `direction`
of any length) returns every face it crosses, nearest first: `point_mm`,
`distance_mm` along the ray, `entering` (into material) or `leaving`, the
face's outward `normal` and `face_area_mm2`. Per ray, `material_mm` is the
length inside material and `starts_inside` says whether the origin is
inside the part. A hit point works as a face point for the tools that take
one. Up to 100 rays per call. Parts only.

Live, on a 40 x 30 x 20 mm block with a 10 mm hole along z: a ray down at
(5, 15) entered the top face (1121.46 mm^2) at 80 mm and left at 100 mm; a
ray along x crossed x 0, 15, 25 and 40 (the hole wall one 628.32 mm^2 face)
for 30 mm of material; a ray down the hole hit nothing; a ray from inside
left after 5 mm with `starts_inside` true.

```json
{"rays": [
  {"origin_mm": [5, 15, 100], "direction": [0, 0, -1]},
  {"origin_mm": [-10, 15, 10], "direction": [1, 0, 0]}
]}
```

---

### `get_material`

Report the material assigned to the active part.

**Prerequisite:** SolidWorks running

**Sample call:**

```json
{}
```

---

### `set_material`

Assign a library material to the active part, e.g. "AISI 1020" or "6061-T6 (SS)".

**Prerequisite:** SolidWorks running

**Parameters:**

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `material_name` | `str` | ✅ | `` | Exact library name, e.g. 'AISI 1020', '6061-T6 (SS)', 'ABS'. Use list_available_materials to find it. |
| `database` | `str?` | — | `None` | Library; 'SOLIDWORKS Materials' when omitted |
| `configuration` | `str?` | — | `None` | Configuration; all configurations when omitted |

**Sample call:**

```json
{
  "material_name": "MCP_Demo_Part"
}
```

---

### `remove_material`

Take the material off the active part, so it has none again: the mass then
comes from the default density (1000 kg/m^3) and a title block's Material
field is empty. `removed` names the material it had (null when it had none).
A 187.2 g steel block weighs 24 g afterwards.

**Prerequisite:** An open part

```json
{}
```

```json
{"configuration": "Default"}
```

---

### `create_material`

Create a material no library holds (a supplier's alloy, a measured density)
and, by default, assign it to the active part. It is written to a library
this server owns (`library`, "MCP Materials" by default) in the first custom
material folder set in SOLIDWORKS (Options > File Locations > Material
Databases), and SOLIDWORKS uses it at once, without a restart. `based_on`
copies a library material's properties first; the values given replace
them. The assignment is read back, with `density_read_kg_m3` measured from
mass / volume. A library the server did not write (the user's own
"Custom Materials", the built-in ones) is never changed; a name already in
the library is refused unless `replace` is set. Live: a 40 x 30 x 20 mm
block weighed 48 g at 2000 kg/m^3, 72 g for a material based on AISI 1020
at 3000 kg/m^3 (keeping its 200 GPa modulus), and 96 g once rewritten at
4000 kg/m^3.

| Parameter | Unit | Default |
|-----------|------|---------|
| `name` | | required |
| `density_kg_m3` | kg/m^3 | required unless `based_on` |
| `elastic_modulus_mpa`, `shear_modulus_mpa` | MPa | from `based_on`, else none |
| `poisson_ratio` | | from `based_on`, else none |
| `yield_strength_mpa`, `tensile_strength_mpa` | MPa | from `based_on`, else none |
| `thermal_conductivity_w_mk` | W/(m K) | from `based_on`, else none |
| `specific_heat_j_kgk` | J/(kg K) | from `based_on`, else none |
| `thermal_expansion_per_k` | 1/K | from `based_on`, else none |
| `classification` | | "Custom" |
| `library` | | "MCP Materials" |
| `apply` | | true |
| `replace` | | false |

```json
{"name": "Supplier 6082", "density_kg_m3": 2700, "elastic_modulus_mpa": 70000, "yield_strength_mpa": 260}
```

```json
{"name": "Light Steel", "based_on": "AISI 1020", "density_kg_m3": 7000}
```

---

### `delete_material`

Delete a material from a library `create_material` wrote; the library file
goes once it is empty. A part keeps the material's name until it is given
another (`set_material`, `remove_material`).

```json
{"name": "Supplier 6082"}
```

---

### `find_appearances` / `apply_appearance` / `list_appearances` / `remove_appearance`

Library appearances: the textures and finishes (`.p2m` files) shipped with
SolidWorks, such as brushed aluminum, oak or polished brass. They change how
the part looks, not its material (`set_material`); a plain colour is
`set_appearance`.

- `find_appearances` searches the install's library by words in the name or
  folder (`"brass"`, `"wood oak"`); leave `search` out to list everything.
- `apply_appearance` puts one on the part (`scope` "part"), the body or the
  face through a model point (`point_mm`). `appearance` is a name, a
  folder/name when a name is shared (`"metal/brass/brushed brass"`), or an
  absolute `.p2m` path. The result is read back.
- `list_appearances` lists each appearance on the part with its targets:
  the part, a body by name or a face by area.
- `remove_appearance` takes one off every target it sits on, or all of them
  when `appearance` is left out; read back.

Live, on a 40 x 30 x 20 mm block: brushed aluminum on the part and brushed
brass on the top face (read back as 1200 mm^2) and on the body listed as two
appearances, brass with two targets; removing brass left only aluminum, and
removing all left none. Parts only.

```json
{"appearance": "brushed brass", "scope": "face", "point_mm": [20, 15, 20]}
```

---

### `set_appearance`

Colour the active part, the body through a model point, or the face through
a model point. `color` is "#RRGGBB" or [r, g, b] from 0 to 255;
`transparency` 0 (opaque) to 1; "none" removes a body's or face's own
colour. The colour is read back. It is how the model looks, not its
material (`set_material`).

```json
{"color": "#0000FF", "scope": "body", "point_mm": [50, 10, 10], "transparency": 0.3}
```

---

### `add_model_note` / `list_model_annotations` / `delete_model_annotation`

Notes on the 3D part or assembly (model-based definition), not a drawing
sheet (`add_note`). `add_model_note` puts `text` at a model point
`position_mm`; with `face_point_mm` it gets a leader to that face.
`list_model_annotations` lists the model's annotations (name, type, text,
position, attachment); `delete_model_annotation` removes one by name.

```json
{"text": "MACHINE THIS FACE", "position_mm": [80, 50, 10], "face_point_mm": [30, 20, 10]}
```

---

### `list_available_materials`

List the materials in the installed SolidWorks material libraries.

**Prerequisite:** SolidWorks running

**Sample call:**

```json
{}
```

---

### `get_custom_properties`

Read the active document's custom properties, such as PartNo, Description or Revision.

**Prerequisite:** SolidWorks running

**Sample call:**

```json
{}
```

---

### `get_cut_list_properties`

Read the active part's cut-list properties, evaluated. A sheet metal part's cut
list carries the flat pattern's Bounding Box Length, Width and Area, Cutting
Length and Sheet Metal Thickness; a weldment's carries member lengths. The cut
list is updated first. Each property comes back as its `value` (the link, e.g.
`"SW-Bounding Box Area@@@Sheet<1>@Part1.SLDPRT"`) and `resolved` (the number as
text, e.g. `"42963.25"`).

**Prerequisite:** SolidWorks running, a sheet metal or weldment part active

**Sample call:**

```json
{}
```

---

### `set_custom_property`

Create or overwrite one text custom property on the active document, e.g. PartNo or DrawnBy.

**Prerequisite:** SolidWorks running

**Parameters:**

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `name` | `str` | ✅ | `` | Property name, e.g. 'PartNo', 'Description', 'DrawnBy' |
| `value` | `str` | ✅ | `` | Text value; may be a $PRP:"SW-Mass" style link |
| `configuration` | `str?` | — | `None` | Configuration; file-level when omitted |

**Sample call:**

```json
{
  "name": "MCP_Demo_Part",
  "value": 50.0
}
```

---

### `export_flat_pattern`

Export the active sheet-metal part's flat pattern to DXF or DWG, for laser or waterjet cutting.

**Prerequisite:** SolidWorks running

**Parameters:**

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `file_path` | `str` | ✅ | `` | Output path ending in .dxf or .dwg |

**Sample call:**

```json
{
  "file_path": "C:\\Temp\\mcp_demo\\part.sldprt"
}
```

---
