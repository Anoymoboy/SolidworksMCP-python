# Automation Tools

Use these when the work should be repeatable: VBA generation, batch processing
and document templates.

> **Prerequisite:** Varies by operation. Batch processing requires writable source and output directories.

**Total tools in this category: 3**

## Recommended order

1. `generate_vba_code` for complex or repetitive operations
2. `batch_process_files` for many files
3. `create_template` for reusable part, assembly, or drawing templates

## Known limits

- Mock mode simulates VBA generation.
- Batch processing still depends on the configured adapter.
- SolidWorks exposes no macro recorder to automation, so there is no tool to
  record one; `execute_macro` runs a recorded macro.
- These tools are for orchestration, not for direct geometry creation.

---

### `generate_vba_code`

Write a VBA macro skeleton for an operation you describe: the SolidWorks connection, the active document and optional error handling, with the operation itself left as a TODO.

**Prerequisite:** SolidWorks running

**Parameters:**

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `operation_description` | `str?` | — | `None` | Description of the operation to generate VBA for |
| `operation_type` | `str?` | — | `None` | Operation type alias |
| `parameters` | `Dict[str, Any]` | ✅ | `` | Operation parameters |
| `target_document` | `str` | — | `Part` | Target document type (Part, Assembly, Drawing) |
| `include_error_handling` | `bool` | — | `True` | Include error handling in generated code |
| `code_style` | `str` | — | `professional` | Code style (simple, professional, advanced) |

**Sample call:**

```json
{
  "parameters": {}
}
```

---

### `batch_process_files`

Run one operation (rebuild, save as, export or property update) on every matching file in a folder.

**Prerequisite:** SolidWorks running

**Parameters:**

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `source_directory` | `str` | ✅ | `` | Directory containing SolidWorks files |
| `operation_type` | `str?` | — | `None` | Type of operation (rebuild, save_as, export, update_properties) |
| `batch_operation` | `str?` | — | `None` | Batch operation alias |
| `target_format` | `str?` | — | `None` | Target format for export operations |
| `file_pattern` | `str?` | — | `None` | File pattern alias |
| `parallel_processing` | `bool` | — | `False` | Parallel processing alias |
| `operation` | `str?` | — | `None` | Operation alias |
| `recursive` | `bool` | — | `False` | Process subdirectories recursively |
| `filter_patterns` | `List[str]` | — | `['*.sldprt', '*.sldasm']` | File patterns to process |

**Sample call:**

```json
{
  "source_directory": "C:\\Temp\\mcp_demo"
}
```

---

### `create_template`

Create a part, assembly or drawing template file (.prtdot, .asmdot, .drwdot) with standard settings.

**Prerequisite:** SolidWorks running

**Parameters:**

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `template_type` | `str` | ✅ | `` | Type of template (part, assembly, drawing) |
| `template_name` | `str` | ✅ | `` | Name for the template |
| `base_file` | `str?` | — | `None` | Base file to create template from |
| `source_model` | `str?` | — | `None` | Source model alias |
| `output_path` | `str?` | — | `None` | Output path alias |
| `include_custom_properties` | `bool` | — | `False` | Include custom properties alias |
| `include_materials` | `bool` | — | `False` | Include materials alias |
| `include_features` | `List[str]` | ✅ | `` | Include features alias |
| `metadata` | `Dict[str, Any]` | — | `{}` | Template metadata and properties |

**Sample call:**

```json
{
  "template_type": "example",
  "template_name": "MCP_Demo_Part",
  "include_features": []
}
```

---

