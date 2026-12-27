# Drawing Tools

Create and edit 2-D technical drawings: add sheets and projected/section/detail/auxiliary views, balloons, place dimensions, notes, and annotations, update title blocks and sheet formats, and run drafting standards checks.

> **Prerequisite:** An active SolidWorks Drawing (.slddrw) document.

**Total tools in this category: 43**

---

### `create_drawing_view`

Place one named view of a part or assembly on the active drawing sheet.

**Prerequisite:** SolidWorks running

**Parameters:**

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `model_path` | `str` | ✅ | `` | Path to the SolidWorks model file |
| `view_type` | `str` | ✅ | `` | Type of view (orthographic, isometric, section, detail) |
| `position_x` | `float` | — | `100.0` | X position in drawing (mm) |
| `position_y` | `float` | — | `200.0` | Y position in drawing (mm) |
| `scale` | `float` | — | the sheet's | View scale factor |
| `orientation` | `str` | — | — | View orientation (front, top, right, isometric, ...); left out, `view_type` is used when it names one (e.g. `isometric`), else front |

**Sample call:**

```json
{
  "model_path": null,
  "view_type": "example"
}
```

---

### `add_dimension`

Dimension view geometry picked by model points (mm, as `list_edges` reports
them): two points for a distance or an angle, one on a circle or arc for a
diameter or radius. The dimension reads the model; its value and text are
read back. `insert_model_dimensions` brings in the model's own dimensions;
use this for what they miss. Dimensions go in model, projected and section
views; a detail view's edges can't be picked, so dimension in its parent.

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `view` | `str` | ✅ | — | The view, e.g. `Drawing View1` |
| `kind` | `str` | ✅ | — | `horizontal`, `vertical`, `aligned`, `diameter`, `radius` or `angle` |
| `points_mm` | `List[List[float]]` | ✅ | — | Model points `[x, y, z]` on the edges or vertices |
| `arc_condition` | string or pair | No | center | For distances, use center, min (near side) or max (far side). A single setting applies to every arc. A pair follows endpoint order. Use center for a straight end. |
| `offset_mm` | `float` | — | `10` | How far the text sits from the geometry (sheet mm) |

```json
{"view": "Drawing View1", "kind": "horizontal", "points_mm": [[0, 20, 10], [60, 20, 10]]}
```

---

### `add_hole_callout`

A hole callout (e.g. `⌀10 THRU`) on a hole, from a model point on its edge as
the view shows it. Works on Hole Wizard and plain cut holes.

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `view` | `str` | ✅ | — | The view |
| `point_mm` | `List[float]` | ✅ | — | Model point `[x, y, z]` on the hole's edge |
| `offset_mm` | `float` | — | `10` | How far the callout sits (sheet mm) |

```json
{"view": "Drawing View1", "point_mm": [35, 20, 10]}
```

---

### `add_gtol`

Add a GD&T feature control frame to the active drawing, e.g. position Ø0.2 (M) to A|B|C.

Attach it to a drawing dimension (`dimension_view` + `dimension_name`; the frame sits under the dimension's text, the usual place for a hole's position tolerance), or place it at `x_mm`/`y_mm` with an optional leader to the edge at `attach_x_mm`/`attach_y_mm`. Add the datums it refers to with `add_datum_tag`.

**Prerequisite:** Active drawing

**Parameters:**

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `characteristic` | `str` | ✅ |  | Geometric characteristic (`position`, `flatness`, `perpendicularity`, `parallelism`, `profile_surface`, `concentricity`) |
| `tolerance` | `float` | ✅ |  | Tolerance value, e.g. 0.2 |
| `diameter_zone` | `bool` | — | `False` | Cylindrical zone: Ø before the tolerance |
| `material_condition` | `str` | — | `none` | Material condition modifier (`none`, `mmc`, `lmc`) |
| `datums` | `list[str]` | — | — | Datum letters, primary first |
| `x_mm` | `float` | — | `0.0` | Frame X on the sheet (mm); not used when on a dimension |
| `y_mm` | `float` | — | `0.0` | Frame Y on the sheet (mm); not used when on a dimension |
| `attach_x_mm` | `float?` | — | `None` | X of a point on the edge the leader points to |
| `attach_y_mm` | `float?` | — | `None` | Y of a point on the edge the leader points to |
| `dimension_view` | `str?` | — | `None` | View holding the dimension to attach to |
| `dimension_name` | `str?` | — | `None` | Model dimension to attach to, e.g. 'D3@Sketch1' (see list_model_dimensions); the frame sits under its text |

**Sample call:**

```json
{
  "characteristic": "position",
  "tolerance": 0.2,
  "diameter_zone": true,
  "material_condition": "mmc",
  "datums": [
    "A",
    "B",
    "C"
  ],
  "dimension_view": "Drawing View1",
  "dimension_name": "D1@Sketch2"
}
```

---

### `add_datum_tag`

Add a datum feature symbol (A, B, C, ...) on an edge of the active drawing.

Use it to mark the datums a feature control frame from `add_gtol` refers to.

**Prerequisite:** Active drawing with an edge at the attach point

**Parameters:**

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `label` | `str` | ✅ |  | Datum letter, e.g. 'A' |
| `attach_x_mm` | `float` | ✅ |  | X of a point on the edge it marks (mm) |
| `attach_y_mm` | `float` | ✅ |  | Y of a point on the edge it marks (mm) |
| `x_mm` | `float` | ✅ |  | Tag X on the sheet (mm) |
| `y_mm` | `float` | ✅ |  | Tag Y on the sheet (mm) |

**Sample call:**

```json
{
  "label": "A",
  "attach_x_mm": 120.0,
  "attach_y_mm": 80.0,
  "x_mm": 135.0,
  "y_mm": 65.0
}
```

---

### `add_note`

Place a text note on the active drawing sheet at a position in millimetres.

**Prerequisite:** SolidWorks running

**Parameters:**

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `text` | `str` | ✅ | `` | Note text content |
| `position_x` | `float` | ✅ | `` | X position for note |
| `position_y` | `float` | ✅ | `` | Y position for note |
| `font_size` | `float` | — | the document's | Font size in points |

**Sample call:**

```json
{
  "text": "example",
  "position_x": 10.0,
  "position_y": 10.0
}
```

---

### `create_section_view`

Cut a section view through a model point of a drawing view. Points are model
millimetres (the frame `list_faces` and `list_edges` report); the tool maps
them onto the sheet through the view. The view goes beside its parent unless
`position_mm` is given, and is read back (`name`, `type`, `scale`, `parent`,
`position_mm`, `outline_mm`).

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `view` | `str` | ✅ | — | The parent view, e.g. `Drawing View1` |
| `through_mm` | `List[float]` | ✅ | — | Model point `[x, y, z]` the cut passes through |
| `direction` | `str` | — | `vertical` | The cutting line in the parent: `vertical` (view to the right) or `horizontal` (below) |
| `label` | `str` | — | next free | The section label |
| `flip` | `bool` | — | `false` | Look from the other side |
| `position_mm` | `List[float]` | — | beside the parent | Sheet `[x, y]` in mm |

```json
{"view": "Drawing View1", "through_mm": [30, 20, 5]}
```

---

### `create_detail_view`

Magnify a circle around a model point of a drawing view. `radius_mm` is
measured on the model; `scale` defaults to twice the parent's.

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `view` | `str` | ✅ | — | The parent view |
| `center_mm` | `List[float]` | ✅ | — | Model point `[x, y, z]` at the circle's centre |
| `radius_mm` | `float` | ✅ | — | The circle's radius on the model |
| `scale` | `str` or `float` | — | twice the parent's | E.g. `"2:1"` or `2` |
| `label` | `str` | — | next free | The detail label |
| `position_mm` | `List[float]` | — | right of the parent | Sheet `[x, y]` in mm |

```json
{"view": "Drawing View1", "center_mm": [30, 20, 10], "radius_mm": 8, "scale": "2:1"}
```

---

### `create_break_view`

Break a long view: the length between two model points comes out and the
ends close up, with break lines across the gap (`direction` `vertical`
shortens the width, `horizontal` the height; `style` straight, zigzag,
curve, small_zigzag or jagged). Returns `removed_mm` (model) and
`shortened_mm` (sheet: the removed length at the view's scale less the
10 mm break gap). Live, x 50-150 mm out of a 200 mm bar at 1:2 shortened
the view 40 mm.

```json
{"view": "Drawing View1", "from_mm": [50, 10, 10], "to_mm": [150, 10, 10]}
```

### `crop_view`

Keep only a circle of a view around a model point (`radius_mm` on the
model), at the view's own scale. A view is cropped once.

```json
{"view": "Drawing View2", "center_mm": [20, 10, 10], "radius_mm": 15}
```

### `add_centerlines`

Add centerlines to every shaft or hole a view shows side-on (end-on ones
take `auto_center_marks`); refused when it adds none. Returns `added` and
the view's `centerlines`.

```json
{"view": "Drawing View3"}
```

### `add_weld_symbol`

An ANSI weld symbol on the edge at a model point: `symbol` fillet, square,
v_groove, bevel, u_groove, j_groove, flare_v, flare_bevel, plug, spot,
seam, stud or surfacing; `size` and `length` texts; `side` arrow (below
the reference line), other (above) or both; `field_weld` and `all_around`.
Each side's texts and both flags are read back.

```json
{"view": "Drawing View1", "edge_point_mm": [30, 40, 10], "symbol": "fillet", "size": 5, "length": 50, "side": "both", "field_weld": true}
```

### `add_datum_target`

A datum target symbol (e.g. `A1`) on the edge at a model point; the view's
datum target count is read back. Datum feature letters are `add_datum_tag`.

```json
{"view": "Drawing View1", "point_mm": [30, 0, 10], "label": "A1"}
```

### `add_drawing_layer` / `list_drawing_layers`

A new layer with a `description`, `color` `[r, g, b]`, `visible` and
`current` (annotations added next go on it), read back; a name already in
use is refused. `list_drawing_layers` gives every layer's name,
description, colour, visibility and which is current.

```json
{"name": "Welds", "description": "weld notes", "color": [255, 0, 0], "current": true}
```

---

### `create_auxiliary_view`

Look square onto a straight, slanted edge of a drawing view (e.g. a chamfer),
so the inclined face shows true size. The view is aligned to the edge's
normal and turned on the sheet to lie square to it; it goes on that normal,
clear of the parent, unless `position_mm` is given. Not from a detail view.

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `view` | `str` | ✅ | — | The parent view |
| `edge_point_mm` | `List[float]` | ✅ | — | Model point `[x, y, z]` on the edge (`list_edges`) |
| `label` | `str` | — | next free | The view label |
| `flip` | `bool` | — | `false` | Look from the edge's other side |
| `position_mm` | `List[float]` | — | on the edge's normal | Sheet `[x, y]` in mm |

```json
{"view": "Drawing View1", "edge_point_mm": [50, 30, 10]}
```

---

### `add_balloons`

Balloon the components of a view with their item numbers (SOLIDWORKS numbers
them as a bill of materials would; no BOM table is needed). Returns the new
`balloons` (`item`), their `count` and `balloons_in_view`; a view whose
components are all ballooned already gets none, which is an error.

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `view` | `str` | ✅ | — | The view to balloon |
| `layout` | `str` | — | `square` | `square`, `circular`, `top`, `bottom`, `left` or `right` |
| `ignore_multiple` | `bool` | — | `true` | One balloon for a component used more than once |

```json
{"view": "Drawing View1", "layout": "square"}
```

---

### `create_projected_view`

Project a view to its left, right, above or below, aligned with it (third
angle: right shows the right side, above the top).

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `view` | `str` | ✅ | — | The parent view |
| `side` | `str` | ✅ | — | `left`, `right`, `above` or `below` |
| `position_mm` | `List[float]` | — | beside the parent | Sheet `[x, y]` in mm, on that side |

```json
{"view": "Drawing View1", "side": "right"}
```

---

### `list_sheets`

List the drawing's sheets in order: each `name`, `current`, `paper_size`,
`width_mm`, `height_mm`, `scale`, `projection`, `format_file` and its
`views`. No parameters.

---

### `add_sheet`

Add a sheet and make it current; new views go on it. The paper size, scale
and projection are the current sheet's unless given; a standard size loads
its standard format. Unnamed, it is called `Sheet<n>`.

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `name` | `str` | — | `Sheet<n>` | The sheet's name (must be free) |
| `paper_size` | `str` | — | the current sheet's | A4, A3, ... (standard sizes) |
| `scale` | `str` or `float` | — | the current sheet's | E.g. `"1:2"` |
| `projection` | `str` | — | the current sheet's | `first` or `third` |

```json
{"name": "Parts", "paper_size": "A4", "scale": "1:2"}
```

Placing a view can reset the sheet's scale: set it with
`update_sheet_format` after the views, as on the first sheet.

---

### `activate_sheet` / `delete_sheet`

`activate_sheet` makes a sheet current by `name`. `delete_sheet` deletes a
sheet and its views (`views_removed`); the only sheet can't be deleted.

```json
{"name": "Sheet1"}
```

### `rename_sheet` / `reorder_sheets`

`rename_sheet` gives a sheet a `new_name` no other sheet has.
`reorder_sheets` takes every sheet's name once, in the order wanted. Both
return the sheets read back.

```json
{"order": ["Details", "Sheet1"]}
```

### `add_general_table`

A table on the current sheet from `rows` of cell texts (all the same
length; the first row is usually the headings), its top-left corner at
`position_mm`. Every cell is read back.

```json
{"rows": [["Item", "Qty"], ["Bolt M6", 4]], "position_mm": [30, 250]}
```

---

### `move_drawing_view` / `align_drawing_view` / `set_view_scale`

Lay out the sheet. `move_drawing_view` puts a view's centre at a sheet
point (mm); views projected from it move along. A projected view stays in
line with its parent (`held_by_alignment` names the axis) unless
`break_alignment` is set. `align_drawing_view` lines a view up
`horizontal`ly or `vertical`ly with another, or frees it (`none`).
`set_view_scale` gives one view its own scale (`"2:1"`, 0.5) or puts it
back on the sheet's (`"sheet"`).

```json
{"view": "Drawing View2", "position_mm": [230, 100], "break_alignment": true}
{"view": "Drawing View3", "to_view": "Drawing View1", "direction": "vertical"}
{"view": "Drawing View3", "scale": "2:1"}
```

---

### `add_surface_finish`

Attach a surface finish symbol to the edge of a view nearest a model point:
`roughness` (maximum Ra, micrometres), `roughness_min`, `machining`
(`required`, `prohibited` or `any`), `method`, `allowance` and
`sampling_length`. The symbol is read back.

```json
{"view": "Drawing View1", "edge_point_mm": [30, 40, 10], "roughness": 3.2,
 "roughness_min": 1.6, "method": "Milled"}
```

---

### `edit_drawing_annotation` / `delete_drawing_annotation`

Name an annotation as `analyze_drawing_annotations` lists it: a note on the
sheet is in the sheet's own view (e.g. `DetailItem2` in `Sheet1`), a
dimension in its view (e.g. `RD1`). Give `view` only when two views share a
name. `edit_drawing_annotation` changes:

- a note's `text`;
- a dimension's `prefix`, `suffix`, `callout_above` or `callout_below`
  (`""` clears one);
- Move a dimension, note, balloon or other movable annotation with `x_mm`
  and `y_mm` from the sheet's lower-left corner. You can also give
  `position_mm` as [x, y]. Choose one form. The reply includes
  `old_position_mm` and `new_position_mm` from the drawing.

It reads everything back. A dimension's value follows the model, so change
it there with `set_dimension`. The sheet format's own items (title block)
are left to `update_title_block`. `delete_drawing_annotation` deletes a
note, dimension or other annotation and lists what is left.

```json
{"name": "RD1", "view": "Drawing View1", "suffix": " TYP", "position_mm": [150, 200]}
```

### `set_drawing_view_exploded`

Shows an assembly view exploded (`exploded` true, the default) or collapses
it. The view shows the exploded view of the configuration it displays, so
the assembly needs one first (`add_explode_step`, then save). The reply
gives the view's `scale` and its outline before and after. Live, a 100 mm
explode step widened a 2:1 view by 200 mm.

```json
{"view": "Drawing View1", "exploded": true}
```

### `add_revision` / `list_revisions`

`add_revision` adds a row to the current sheet's revision table, making the
table (SOLIDWORKS' standard revision block) the first time. `revision`
defaults to the next label (A first) and `date` to today; a label already in
the table is refused. `list_revisions` reads the table back (`revisions`,
`current`, `table` false when there is none).

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `description` | `str` | ✅ | — | What changed |
| `revision` | `str` | — | next label | E.g. `B` |
| `date` | `str` | — | today | `YYYY-MM-DD` |
| `approved` | `str` | — | — | Who approved it |

```json
{"description": "Hole moved 5 mm", "approved": "MS"}
```

---

### `update_sheet_format`

Set the paper size, scale, projection angle or sheet format; what is left out
stays. A standard size loads its standard format (with a title block); a
custom size has none; a format file brings its own size. Read back from the
sheet, with `previous`.

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `paper_size` | `str` | — | unchanged | `A4`...`A0`, `A`...`E` (`A4 portrait`, `A portrait`) or `custom` |
| `width_mm`, `height_mm` | `float` | with `custom` | — | A custom sheet's size |
| `scale` | `str` or `float` | — | unchanged | E.g. `"1:2"`; the views follow it |
| `projection` | `str` | — | unchanged | `first` or `third` |
| `format_file` | `str` | — | — | A `.slddrt` sheet format |

```json
{"paper_size": "A3", "scale": "1:2", "projection": "first"}
```

---

### `auto_dimension_view`

Dimension one view automatically. Every dimension added is read back with its
value and text.

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `view` | `str` | ✅ | — | The view |
| `scheme` | `str` | — | `baseline` | `baseline`, `chain` or `ordinate` |

```json
{"view": "Drawing View1"}
```

---

### `check_drawing_standards`

Check the active drawing against a drafting standard and score it.

**Prerequisite:** SolidWorks running

**Sample call:**

```json
{}
```

---

### `create_technical_drawing`

Place a model's three standard views (front, top and side) on the active drawing sheet in one call.

**Prerequisite:** SolidWorks running

**Parameters:**

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `template` | `str?` | — | `None` | Drawing template file path |
| `model_file` | `str?` | — | `None` | Model file to create drawing from |
| `sheet_size` | `str` | — | `A3` | Sheet size |
| `title` | `str` | — | `` | Drawing title |
| `output_path` | `str?` | — | `None` | Output drawing path |
| `sheet_format` | `str?` | — | `None` | Sheet format |
| `scale` | `str` | — | `1:1` | Drawing scale |
| `auto_populate_views` | `bool` | — | `False` | Automatically populate standard views |

**Sample call:**

```json
{}
```

---

### `add_drawing_view`

Place one named view of a part or assembly on the active drawing sheet; the same as `create_drawing_view`.

**Prerequisite:** SolidWorks running

**Parameters:**

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `drawing_path` | `str?` | — | `None` | Path to drawing file |
| `view_name` | `str?` | — | `None` | Name of the drawing view |
| `operation` | `str` | — | `add` | Operation to perform (create, update, delete) |
| `model_file` | `str?` | — | `None` | Model file path |
| `view_type` | `str?` | — | `None` | Type of view |
| `parent_view` | `str?` | — | `None` | Parent view alias |
| `position` | `List[float]?` | — | `None` | View position |
| `scale` | `str?` | — | `None` | View scale |
| `parameters` | `Dict[str, Any]` | — | `{}` | View parameters |

**Sample call:**

```json
{}
```

---

### `add_annotation`

Add an annotation (a note, balloon or surface-finish symbol) to the active drawing.

**Prerequisite:** SolidWorks running

**Parameters:**

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `drawing_path` | `str?` | — | `None` | Path to drawing file |
| `annotation_type` | `str` | ✅ | `` | Type of annotation (note, balloon, surface_finish, etc.) |
| `text` | `str` | ✅ | `` | Annotation text content |
| `position_x` | `float?` | — | `None` | X position for annotation |
| `position_y` | `float?` | — | `None` | Y position for annotation |
| `position` | `List[float]?` | — | `None` | Annotation position |
| `font_size` | `float` | — | `12.0` | Font size in points |
| `drawn_by` | `str` | — | `` | Drawn by field |
| `checked_by` | `str` | — | `` | Checked by field |
| `approved_by` | `str` | — | `` | Approved by field |
| `drawing_number` | `str` | — | `` | Drawing number |

**Sample call:**

```json
{
  "annotation_type": "example",
  "text": "example"
}
```

---

### `update_title_block`

Fill in the title block. Each field is written as the property the standard
title blocks read and read back; the reply lists the sheet notes that show
it, and `not_shown` the fields this sheet's format shows nowhere. `title` is
the model's `Description` (the part changes); the standard formats show the
file name in the drawing number box.

| Parameter | Property | Description |
|-----------|----------|-------------|
| `title` | model `Description` | The title |
| `drawing_number` | `DrawingNo` | The drawing number |
| `drawn_by` | `DrawnBy` | Drawn by |
| `date` | `DrawnDate` | The drawn date |
| `checked_by` | `CheckedBy` | Checked by |
| `approved_by` | `EngineeringApproval` | Approved by |
| `revision` | `Revision` | The revision |
| `company` | `CompanyName` | The company |

```json
{"title": "Plate", "drawn_by": "MS", "revision": "A"}
```

---

### `auto_center_marks`

Insert centre marks on the holes, slots and (optionally) fillets of one drawing view.

**Prerequisite:** Active drawing containing the named view

**Parameters:**

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `view_name` | `str` | ✅ | `` | Name of a view on the active drawing, e.g. 'Drawing View1' |
| `mark_holes` | `bool` | — | `true` | Mark holes / bores |
| `mark_fillets` | `bool` | — | `false` | Mark fillets |
| `mark_slots` | `bool` | — | `true` | Mark slots |

**Sample call:**

```json
{
  "view_name": "Drawing View1"
}
```

---

### `list_drawing_views`

List the views on the active drawing, by name.

**Prerequisite:** Active drawing

**Parameters:** none

**Sample call:**

```json
{}
```

**Sample response:**

```json
{
  "status": "success",
  "message": "3 view(s): Drawing View1, Drawing View2, Drawing View3",
  "views": ["Drawing View1", "Drawing View2", "Drawing View3"],
  "count": 3
}
```

---
