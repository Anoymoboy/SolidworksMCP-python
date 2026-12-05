# Drawing Analysis Tools

Quality-gate your drawings. Analyse dimensions, annotations, view coverage, and GD&T compliance. Generate formal drawing reports and compare drawing revisions. Suitable for automated QA pipelines.

> **Prerequisite:** An active Drawing document open in SolidWorks.

**Total tools in this category: 8**

---

### `analyze_drawing_comprehensive`

Run every drawing check (dimensions, views, annotations, standards) on a drawing file in one call.

**Prerequisite:** SolidWorks running

**Parameters:**

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `drawing_path` | `str` | ✅ | `` | Path to drawing file (.slddrw) |
| `analysis_type` | `str` | — | `comprehensive` | Analysis type (comprehensive, dimensions, views, annotations) |
| `analysis_depth` | `str` | — | `Basic` | Analysis depth level |
| `standards_check` | `bool` | — | `True` | Check against drafting standards |
| `generate_report` | `bool` | — | `True` | Generate detailed report |

**Sample call:**

```json
{
  "drawing_path": "C:\\Temp\\mcp_demo\\file.sldprt"
}
```

---

### `analyze_drawing_dimensions`

Every dimension on the active drawing: `view`, `name`, `kind`, `value` (mm,
degrees for an angle), `units`, `text` and `driven`, with `count` and
`per_view` counts. Read-only. `drawing_path`, when given, is opened first.

```json
{}
```

---

### `analyze_drawing_annotations`

Every annotation on the sheet and in each view: `view`, `type` (note,
dimension, center_mark, gtol, datum_tag, ...), `name`, `text` for notes and
`dangling`, with `count`, `by_type`, `per_view` and `dangling` totals. The
sheet format's own items (title block labels and fields) are counted apart in
`sheet_format_items`. Read-only; `drawing_path`, when given, is opened first.

```json
{}
```

---

### `check_drawing_compliance`

Check a drawing's title block and sheet format against a drafting standard (ISO, ANSI or DIN).

**Prerequisite:** SolidWorks running

**Parameters:**

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `drawing_path` | `str` | ✅ | `` | Path to drawing file |
| `standard` | `str` | — | `ISO` | Standard to check against (ISO, ANSI, DIN) |
| `standards_to_check` | `List[str]` | ✅ | `` | Standards list alias |
| `check_title_block` | `bool` | — | `True` | Check title block compliance |
| `check_sheet_format` | `bool` | — | `True` | Check sheet format compliance |

**Sample call:**

```json
{
  "drawing_path": "C:\\Temp\\mcp_demo\\file.sldprt",
  "standards_to_check": []
}
```

---

### `analyze_drawing_views`

Describe every view on the active drawing: `name`, `type` (model, section,
detail, projected, ...), `orientation`, `scale` (e.g. `"2:1"`),
`scale_decimal`, `parent`, `model`, `position_mm` and `outline_mm` (sheet
mm). Read-only. `drawing_path`, when given, is opened first.

```json
{}
```

---

### `generate_drawing_report`

Write a quality report that combines every drawing check.

**Prerequisite:** SolidWorks running

**Sample call:**

```json
{}
```

---

### `compare_drawing_versions`

Compare two drawing files on disk: whether they are byte-identical, and how their sizes differ.

**Prerequisite:** SolidWorks running

**Sample call:**

```json
{}
```

---

### `validate_drawing_completeness`

Check the active drawing for what it lacks. `complete` is true when nothing
is missing; each finding has a `code` and a `message` naming the tool that
fixes it:

| Code | Meaning | Fix with |
|------|---------|----------|
| `no_views` | The sheet has no view | `create_drawing_view` |
| `view_without_dimensions` | A model, projected or section view has none (pictorial and detail views are left out) | `add_dimension`, `auto_dimension_view` |
| `view_off_sheet` | A view's geometry runs past the sheet's edge | `position_mm`, `update_sheet_format` |
| `empty_title_field` | A title block field the format shows is empty | `update_title_block` |
| `model_dimension_not_shown` | No drawing dimension shows a model dimension's size (by name or value) | `add_dimension`, `create_projected_view` |

Read-only; `drawing_path`, when given, is opened first.

```json
{}
```

---
