# Template Management Tools

Create, extract, apply, compare, and library-manage SolidWorks document templates (.prtdot, .asmdot, .drwdot) and sheet formats. Enables standardised document creation across teams and projects.

> **Prerequisite:** Valid template file paths. Library operations require a configured template library path.

**Total tools in this category: 2**

---

### `compare_templates`

Compare two template files on disk: whether they are byte-identical, and how their sizes differ.

**Prerequisite:** SolidWorks running

**Parameters:**

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `template1_path` | `str` | ✅ | `` | Path to first template |
| `template2_path` | `str` | ✅ | `` | Path to second template |
| `comparison_type` | `str` | — | `full` | Comparison type (full, properties, dimensions) |
| `comparison_depth` | `str` | — | `full` | Comparison depth alias |
| `include_properties` | `bool` | — | `True` | Include properties |
| `include_dimensions` | `bool` | — | `True` | Include dimensions |
| `include_materials` | `bool` | — | `True` | Include materials |
| `generate_report` | `bool` | — | `True` | Generate comparison report |

**Sample call:**

```json
{
  "template1_path": "C:\\Temp\\mcp_demo\\file.sldprt",
  "template2_path": "C:\\Temp\\mcp_demo\\file.sldprt"
}
```

---

### `list_template_library`

List the templates in the shared template library.

**Prerequisite:** SolidWorks running

**Sample call:**

```json
{}
```

---
