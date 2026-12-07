# Engineering Data Tools

Read and edit the data drawings, BOMs and analyses are built from: every model dimension by name, measurements between faces, edges and vertices, materials, custom properties, and sheet-metal flat patterns.

> **Prerequisite:** An active Part (or Assembly, for dimensions and measuring) document.

**Total tools in this category: 14**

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
