# Export Tools

Convert SolidWorks models to industry-standard interchange and manufacturing formats: STEP, IGES, STL, PDF, DWG, and raster images. Includes a batch-export tool for processing whole directories.

> **Prerequisite:** An active document or a valid file path to an existing model.

**Total tools in this category: 19**

---

### `validate_export`

Check an export before handing it off. The tool measures the active model
first. It opens STEP, IGES or Parasolid in a temporary document, closes it
without saving and reactivates the original.

| Parameter | Type | Default | Description |
|---|---|---|---|
| `file_path` | string | Required | File ending in .step, .stp, .igs, .iges, .x_t, .x_b or .stl |
| `expected` | object | Active model | Supply `volume_mm3` and optionally `solid_bodies` to override the reference |
| `volume_tolerance_pct` | number | 0.5 | Maximum absolute percentage difference |

```json
{"file_path":"C:/work/block.step","expected":{"solid_bodies":1,"volume_mm3":24000}}
```

Read `matches` and `problems` even when the call succeeds. The reply includes
`file`, `solid_bodies`, `surface_bodies`, `volume_mm3`, `expected_volume_mm3`
and `volume_error_pct`. An unexpected sheet or load problem also fails the check.
For a zero reference and nonzero volume, the percentage is undefined (null).

Binary and ASCII STL files are read directly. Export in millimetres. The
tool sums signed triangle volumes and reports `triangle_count`. Both body
counts are null. Use a closed, consistently oriented mesh. Curves are
faceted, so a coarser mesh may need a larger tolerance. Matching volume
and counts cannot establish that features are in the right locations.

### Whole models and selections

STEP, IGES, Parasolid, SAT, STL, 3MF, AMF, IFC, VDA-FS and glTF exports
clear the active selection before saving. This includes bodies left selected
by an extrude. The reply gives `selection_cleared`, including zero when
nothing was selected. If clearing fails, the export stops.

Set `selected_only` to `true` to keep the selection. The reply gives
`selection_count` across all marks. An empty selection returns
`invalid_input`. This count describes selected entities, not the number
of bodies in the file. For STL the volume check still compares the mesh
with the whole model.

The same rule applies to model exports through `save_as` and `save_file`.
For `convert_file_format` and `batch_export`, check each file's result.
Use selected-only conversion only for documents with an existing selection.
PDF, DWG and image exports leave selections alone.

---

### `export_step`

Export the active document to STEP, like File > Save As with the STEP type.

**Prerequisite:** Active or specified model document

**Parameters:**

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `file_path` | `str` | ✅ | `` | Full path for the exported file |
| `format_type` | `str` | — | `None` | Export format (step, iges, stl, pdf, dwg, jpg, png) |
| `options` | `Dict[str, Any]?` | — | `None` | Format-specific export options |
| `selected_only` | `bool` | — | `False` | Keep a nonempty selection. By default export the whole model and clear all selections. |

**Sample call:**

```json
{
  "file_path": "C:\\Temp\\mcp_demo\\part.sldprt",
  "format_type": "step"
}
```

---

### `export_iges`

Export the active document to IGES, like File > Save As with the IGES type.

**Prerequisite:** Active or specified model document

**Parameters:**

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `file_path` | `str` | ✅ | `` | Full path for the exported file |
| `format_type` | `str` | — | `None` | Export format (step, iges, stl, pdf, dwg, jpg, png) |
| `options` | `Dict[str, Any]?` | — | `None` | Format-specific export options |
| `selected_only` | `bool` | — | `False` | Keep a nonempty selection. By default export the whole model and clear all selections. |

**Sample call:**

```json
{
  "file_path": "C:\\Temp\\mcp_demo\\part.sldprt",
  "format_type": "step"
}
```

---

### `export_parasolid`

Export the active part or assembly to Parasolid: `.x_t` (text) or `.x_b`
(binary), the native solid format many CAD and CAM systems read without a
translation. The reply gives the file's encoding and size (a text file's
banner is checked); `import_model` reads it back.

```json
{"file_path": "C:/out/bracket.x_t"}
```

A 60 x 40 x 10 mm block exported to both imported back as one body of
24 000 mm³ (measured live).

---

### `print_document`

Print the active drawing, part or assembly to an installed printer
(Windows' default when `printer` is left out), with no dialogs. Drawing
`sheets` are 'all', 'current' or [first, last]; `copies` 1 to 99. A
printer that prints to a file (Microsoft Print to PDF) needs `output_file`,
and the file is read back (size, PDF pages). An unknown printer is refused
with the installed ones.

```json
{"printer": "Microsoft Print to PDF", "sheets": [1, 2], "output_file": "C:/out/plate.pdf"}
```

---

### `export_3mf`

Export the active part or assembly to 3MF for 3D printing. Unlike STL, 3MF
carries its unit; the reply reads the package back and places every part where
the file places it, repeats included:

- `unit`, and `objects`, the definitions in the file
- `instances`, the meshes placed in the build
- `vertices`, `triangles`, `bounding_box_mm`, `min_mm` and `max_mm` of the whole build

A file that cannot be measured with certainty is an error and stays on disk: an
unknown unit, a coordinate that is missing or not finite, a triangle that names
no vertex, objects kept in another part of the package, or several models.

```json
{"file_path": "C:/out/bracket.3mf"}
```

The block read back as 12 triangles and a 60 x 40 x 10 mm box in
millimetres; an assembly of three blocks as 3 instances, 36 triangles and its
110 x 130 x 55 mm box at the model's own coordinates (measured live).

---

### `export_sat`, `export_amf`, `export_ifc`, `export_vda`

Export the active part or assembly to ACIS (`.sat`), AMF (`.amf`, a mesh
with its unit, for additive manufacturing), IFC (`.ifc`, IFC2x3 for BIM) or
VDA-FS (`.vda`, automotive surfaces), each read back from the file: the
ACIS version, the AMF unit, mesh counts and `bounding_box_mm`, the IFC
schema, the VDA-FS version.

```json
{"file_path": "C:/out/bracket.amf"}
```

Live, the 60 x 40 x 10 mm block wrote ACIS 33.0.1, an AMF mesh of 12
triangles and a 60 x 40 x 10 mm box, IFC2X3 and VDA-FS 2.0. OBJ, VRML and
eDrawings are not offered: SOLIDWORKS does not write OBJ through the API,
and VRML and eDrawings open dialogs that stall it.

---

### `export_stl`

Write the active part or assembly to one STL file, all components together.
The folder is created if needed. An existing file is replaced. SolidWorks export
preferences are read back before saving and restored after the save attempt.

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `file_path` | string | Required | Output path ending in .stl |
| `quality` | string | `fine` | `coarse`, `fine` or `custom` |
| `deviation_mm` | number | Omitted | Greater than 0 and at most 10 mm |
| `angle_deg` | number | Omitted | Greater than 0 and at most 90 degrees |
| `units` | string | `mm` | `mm`, `cm`, `m` or `in`. Select the same units when importing. |
| `binary` | boolean | `true` | Set to `false` for ASCII |
| `max_volume_error_pct` | number | Omitted | Maximum absolute volume error in percent, at least 0 |
| `format_type` | string | Omitted | Optional compatibility field. Use `stl`. |
| `selected_only` | `bool` | — | `False` | Keep a nonempty selection. By default export the whole model and clear all selections. |

Supply both tolerances only for `custom`. Smaller values refine curved faces.
The tolerances always use millimetres and degrees, even for inch output.

```json
{
  "file_path": "C:\\Temp\\mcp_demo\\part.stl",
  "quality": "custom",
  "deviation_mm": 0.01,
  "angle_deg": 5,
  "max_volume_error_pct": 0.2
}
```

The `export` result includes `triangles`, `stl_volume_mm3`, `bounding_box_mm`,
`min_mm` and `max_mm` read from the file. SolidWorks moves a mesh with negative
coordinates into positive space unless its own STL option "Do not translate STL
output data to positive space" is on, so `min_mm` can differ from the model. Volume assumes a closed mesh with consistent face orientation. When
mass properties give a positive volume, `model_volume_mm3` and
`volume_error_pct` are included. The percentage is 100 times the absolute
volume difference divided by model volume. If a requested limit is exceeded
or model volume is unavailable for that check, the tool returns an error
with measurements under `data`. The file stays on disk.

---

### `export_pdf`

Export the active document to PDF, like File > Save As with the PDF type.

**Prerequisite:** Active or specified drawing document

**Parameters:**

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `file_path` | `str` | ✅ | `` | Full path for the exported file |
| `format_type` | `str` | — | `None` | Export format (step, iges, stl, pdf, dwg, jpg, png) |
| `options` | `Dict[str, Any]?` | — | `None` | Format-specific export options |

**Sample call:**

```json
{
  "file_path": "C:\\Temp\\mcp_demo\\part.sldprt",
  "format_type": "step"
}
```

---

### `export_dwg`

Export the active document to DWG, like File > Save As with the DWG type.

**Prerequisite:** Active or specified drawing document

**Parameters:**

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `file_path` | `str` | ✅ | `` | Full path for the exported file |
| `format_type` | `str` | — | `None` | Export format (step, iges, stl, pdf, dwg, jpg, png) |
| `options` | `Dict[str, Any]?` | — | `None` | Format-specific export options |

**Sample call:**

```json
{
  "file_path": "C:\\Temp\\mcp_demo\\part.sldprt",
  "format_type": "step"
}
```

---

### `export_image`

Save a picture of the active model in a standard view, as PNG or JPG, at a chosen size.

**Prerequisite:** Active document

**Parameters:**

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `file_path` | `str?` | — | `None` | Full path for the exported image |
| `output_path` | `str?` | — | `None` | Alternative output path |
| `model_path` | `str?` | — | `None` | Path to the model file |
| `format_type` | `str` | — | `jpg` | Image format (jpg, png, bmp, tiff) |
| `format` | `str?` | — | `None` | Alternative format field |
| `image_format` | `str?` | — | `None` | Image format alias |
| `width` | `int` | — | `1920` | Image width in pixels |
| `height` | `int` | — | `1080` | Image height in pixels |
| `resolution` | `str?` | — | `None` | Resolution alias |
| `view_orientation` | `str` | — | `isometric` | View orientation (front, top, right, isometric, current) |
| `orientation` | `str?` | — | `None` | Alternative orientation field |

**Sample call:**

```json
{}
```

---

### `set_model_section`

Cut the active part or assembly on screen with a plane (View > Display >
Section View), then take a picture with `export_image` to show the inside.
Only the view is cut: the model, its mass and its drawings do not change.
`offset_mm` moves the cut along the plane's normal; `reverse` keeps the
other side. A section already shown is replaced (`replaced`). The section
is read back.

```json
{"plane": "Right Plane", "offset_mm": 20}
```

---

### `clear_model_section`

Take the on-screen section cut off, so the whole model shows again.
`removed` is the section that was shown (null when none was).

```json
{}
```

---

### `set_view`

Turn the active part or assembly to a standard view (front, back, left,
right, top, bottom, isometric, dimetric, trimetric), zoom to fit (on by
default) and choose the display mode (wireframe, hidden_lines_removed,
hidden_lines_visible, shaded, shaded_with_edges). Anything left out stays
as it is. Only the view changes. The view is read back (`orientation`,
`toward_viewer`, `scale`, `display_mode`) and one that does not read as
asked is an error. `export_image` sets its own view for its picture.

```json
{"orientation": "top", "display_mode": "shaded_with_edges"}
```

A 40 x 30 x 20 mm block, measured live: top read toward the viewer
(0, 1, 0), right (1, 0, 0), isometric (0.577, 0.577, 0.577); a second zoom
to fit gave the same scale.

---

### `get_view`

Read the view: `orientation` (a standard view, or "custom" after turning it
by hand), `toward_viewer` (model coordinates), `scale` and `display_mode`.

```json
{}
```

---

### `batch_export`

Export every matching SolidWorks file in a folder to one format, each opened
silently, exported and closed again (as `convert_file_format`). Drawings are
skipped for model formats and parts and assemblies for pdf and dwg. Files go to
`output_directory` under the same sub-folders; one failing file is reported
and the rest go on. At most 100 files per call. Returns `exported`, `skipped`,
`failed` and `counts`, and `warnings` when a file was not closed again (it could
not be, or somebody changed it meanwhile).

Live: a folder holding a 40 x 30 x 20 mm block and a 30 x 30 x 10 mm plate
gave two STL files whose bounding boxes measured exactly those sizes.

**Prerequisite:** Writable source and output directories

**Parameters:**

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `source_directory` | `str` | ✅ | `` | Directory containing SolidWorks files |
| `output_directory` | `str` | ✅ | `` | Directory for exported files |
| `format_type` | `str?` | — | `None` | Target export format |
| `export_format` | `str?` | — | `None` | Alternative export format |
| `file_pattern` | `str?` | — | `None` | File pattern alias |
| `recursive` | `bool` | — | `False` | Search subdirectories recursively |
| `include_subdirectories` | `bool` | — | `False` | Include subdirectories in search |
| `file_patterns` | `List[str]` | — | `['*.sldprt', '*.sldasm', '*.slddrw']` | File patterns to include |
| `selected_only` | `bool` | — | `False` | For model exports, keep and require a selection in each source document. |

**Sample call:**

```json
{
  "source_directory": "C:/Temp/mcp_demo",
  "output_directory": "C:/Temp/mcp_demo/exports",
  "format_type": "step"
}
```

---
