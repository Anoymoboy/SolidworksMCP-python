# Macro Recording Tools

Record, replay, analyse, and optimise SolidWorks VBA macros. Create macro libraries for reuse, batch-execute recorded macros, and profile performance hot-spots. Ideal for capturing manual workflows and converting them to automated, repeatable sequences.

> **Prerequisite:** SolidWorks running. Macro execution requires a valid .swp file path.

**Total tools in this category: 1**

---

### `execute_macro`

Run a binary SolidWorks macro (.swp, or legacy .swb) in the running SolidWorks, calling its `main` procedure once.

**Prerequisite:** SolidWorks running

**Parameters:**

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `macro_path` | `str?` | — | `None` | Path to a binary macro (.swp or .swb) |
| `macro_file` | `str?` | — | `None` | Alternative to macro_path (.swp or .swb) |
| `parameters` | `Dict[str, Any]` | — | — | Macro parameters |
| `target_file` | `str?` | — | `None` | Target file |
| `execution_mode` | `str?` | — | `None` | Execution mode |
| `pause_on_error` | `bool` | — | `False` | Pause on error |
| `log_execution` | `bool` | — | `False` | Log execution |
| `execution_parameters` | `Dict[str, Any]?` | — | `None` | Execution parameters |
| `repeat_count` | `int` | — | `1` | Number of times to execute |
| `pause_between_runs` | `float` | — | `0.0` | Pause between executions in seconds |
| `proc_name` | `str` | — | `main` | Procedure to call |

**Sample call:**

```json
{
  "parameters": {}
}
```

---

