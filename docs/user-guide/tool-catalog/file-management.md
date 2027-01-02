# File Management Tools

Open, save, and manage SolidWorks documents. Load parts and assemblies, save-as with new names or paths, manage custom file properties, and convert between file formats.

> **Prerequisite:** SolidWorks running. File-write operations need writable output paths.

**Total tools in this category: 33**

---

### `save_file`

Save the active document, to its own path or to a new path in its own format.

**Prerequisite:** Active open document

**Parameters:**

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `force_save` | `bool` | — | `True` | Force save even if no changes |
| `file_path` | `str?` | — | `None` | Optional output path. If omitted, saves the current active document. |
| `selected_only` | `bool` | — | `False` | For model exports, keep and require a selection in each source document. |

**Sample call:**

```json
{}
```

---

### `save_as`

Save the active document under a new path, as a SolidWorks file or in an exchange format such as STEP or IGES.

**Prerequisite:** Active open document, writable output path

**Parameters:**

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `file_path` | `str` | ✅ | `` | Full path for the new file |
| `format_type` | `str` | — | `solidworks` | File format (solidworks, step, iges, etc.) |
| `overwrite` | `bool` | — | `False` | Overwrite existing file |
| `selected_only` | `bool` | — | `False` | Keep a nonempty selection. By default export the whole model and clear all selections. |

**Sample call:**

```json
{
  "file_path": "C:\\Temp\\mcp_demo\\part.sldprt"
}
```

---

### `get_file_properties`

Report the active document's file details: name, path, size, dates, type, configuration and unsaved changes.

**Prerequisite:** Active document

**Sample call:**

```json
{}
```

---

### `get_model_info`

Report the active document's title, path, type, active configuration, unsaved changes, feature count and rebuild status.

**Prerequisite:** Active document

**Sample call:**

```json
{}
```

---

### `list_features`

List the feature tree of the active part or assembly, in order.

**Prerequisite:** Active document

**Parameters:**

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `include_suppressed` | `bool` | — | `False` | Include suppressed features in the returned list |
| `max_assembly_depth` | `int` | — | `2` | For Assembly documents, how many levels of sub-assembly to recurse into when flattening component features. Ignored for Part documents. |

**Sample call:**

```json
{}
```

---

### `classify_feature_tree`

Classify the active model's kind (part, sheet metal, assembly, drawing and so on) from its feature tree, and suggest how to work on it.

Useful for routing between direct MCP modeling, VBA-backed workflows, assembly planning,
and low-confidence “inspect more” cases before any write operations.

**Prerequisite:** Active document, unless you pass `model_info` and `features` explicitly

**Parameters:**

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `include_suppressed` | `bool` | — | `True` | Include suppressed features when reading the active model tree |
| `model_info` | `Dict[str, Any]?` | — | `None` | Optional pre-fetched model-info payload |
| `features` | `List[Dict[str, Any]]?` | — | `None` | Optional pre-fetched feature-tree payload |

**Sample call:**

```json
{}
```

---

### `list_configurations`

List the names of the active model's configurations.

**Prerequisite:** Active document

**Sample call:**

```json
{}
```

---

### `manage_file_properties`

Read or change the file-level properties of a SolidWorks file on disk.

**Prerequisite:** Active document

**Parameters:**

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `operation` | `str` | ✅ | `` | Operation to perform (copy, move, delete, rename) |
| `source_path` | `str?` | — | `None` | Source file path |
| `file_path` | `str?` | — | `None` | Alternative file path |
| `target_path` | `str?` | — | `None` | Target file path (for copy/move/rename) |
| `properties` | `Dict[str, Any]?` | — | `None` | File properties to set |
| `parameters` | `Dict[str, Any]?` | — | `None` | Operation parameters |
| `include_system` | `bool` | — | `False` | Include system properties |

**Sample call:**

```json
{
  "operation": "example"
}
```

---

### `convert_file_format`

Convert a SolidWorks part, assembly or drawing on disk to another format in
one call: the file is opened silently, exported and closed again. A file that
was already open is exported where it is and stays open, and the document that
was active before is active again afterwards. Parts and assemblies go to step,
iges, stl, parasolid, sat, 3mf, amf, ifc, vda, glb or jpg; drawings to pdf,
dwg or jpg. The output goes beside the source with the format's extension
unless `target_file` names it. The written file is checked on disk.

Only the file the tool opened is closed, also when the export fails. It stays
open when it has unsaved changes by then (another client or a person edited it),
when that cannot be read, or when somebody else may have opened it. When it
could not be closed, or the earlier document could not be made active again, the
reply says so under `warnings` (`closed` is then `false`), or in the error.

Live: a closed 40 x 30 x 20 mm block went to an ISO-10303-21 STEP file and
was closed again while an unsaved part stayed active; an already open plate
stayed open after its STEP export.

**Prerequisite:** Valid source file path

**Parameters:**

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `source_file` | `str` | ✅ | `` | Source file path |
| `target_file` | `str?` | — | `None` | Target file path |
| `source_format` | `str?` | — | `None` | Source file format |
| `target_format` | `str` | ✅ | `` | Target file format |
| `output_path` | `str?` | — | `None` | Alternative output path |
| `conversion_options` | `Dict[str, Any]?` | — | `None` | Conversion options |
| `quality` | `str` | — | `high` | Conversion quality |
| `units` | `str` | — | `mm` | Units |
| `invalid_format` | `str?` | — | `None` | Invalid format for testing |
| `selected_only` | `bool` | — | `False` | For model exports, keep and require a selection in each source document. |

**Sample call:**

```json
{
  "source_file": "C:/Parts/bracket.SLDPRT",
  "target_format": "step"
}
```

---

### `batch_file_operations`

Copy, move, rename or delete SolidWorks files on disk in one call.

**Prerequisite:** Writable directories

**Parameters:**

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `operation` | `str` | ✅ | `` | Operation to perform (copy, move, delete, rename) |
| `source_path` | `str?` | — | `None` | Source file path |
| `file_path` | `str?` | — | `None` | Alternative file path |
| `target_path` | `str?` | — | `None` | Target file path (for copy/move/rename) |
| `properties` | `Dict[str, Any]?` | — | `None` | File properties to set |
| `parameters` | `Dict[str, Any]?` | — | `None` | Operation parameters |
| `include_system` | `bool` | — | `False` | Include system properties |

**Sample call:**

```json
{
  "operation": "example"
}
```

---

### `import_model`

Open a STEP (`.step`, `.stp`), IGES (`.igs`, `.iges`) or Parasolid (`.x_t`,
`.x_b`) file as a SOLIDWORKS part or assembly, with real geometry (3D
Interconnect is turned off for the import and put back). The reply reads the
result back so you can check it, and `save_as` writes a `.sldprt` (or
`.sldasm` for an assembly), for instance to insert it into an assembly.

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `file_path` | `str` | ✅ | — | The neutral file |
| `save_as` | `str` | — | — | A `.sldprt` / `.sldasm` to save the import as |
| `bodies` | list | — | All | Keep only these names or 1-based indexes in a newly imported part |
| `overwrite` | `bool` | — | `False` | Let save_as replace a file already there |

The reply reports `solid_bodies`, `surface_bodies`, solid `volume_mm3`,
`load_code`, translated `errors` and `warnings`, and `problems`. A surface-only
part has zero solid volume. For parts, `body_names` lists solids first and
then sheets. For example, `"bodies": [1]` keeps the first body. Check names
when order matters. The tool verifies the remaining names before saving.
For assemblies it totals component bodies and leaves the assembly intact.

```json
{"file_path": "C:/supplier/bracket.step", "save_as": "C:/work/bracket.sldprt"}
```

A 60 x 40 x 10 mm block exported to STEP and to IGES imported back as one
body of 24 000 mm³ with a 60 x 40 x 10 mm box (measured live).

---

### `import_dxf`

Import a 2-D DXF or DWG file into a new part as a sketch (on the Front
Plane), in the file's `unit` (mm, cm, m, in or ft). The reply counts the
segments by kind and gives the sketch's `size_mm`; the sketch is selected,
so `create_extrusion` builds from it next. `save_as` writes a `.sldprt`.
SOLIDWORKS imports only into a new document: an empty, unsaved part that
was active (just made by `create_part`) is closed and its name given to the
import (`replaced_part`).

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `file_path` | `str` | ✅ | — | The `.dxf` or `.dwg` file |
| `unit` | `str` | — | `mm` | The file's unit |
| `save_as` | `str` | — | — | A `.sldprt` to save the part as |
| `overwrite` | `bool` | — | `False` | Let save_as replace a file already there |

```json
{"file_path": "C:/cad/plate.dxf", "unit": "mm"}
```

Live, a DXF of a 60 x 40 mm rectangle with an r 5 mm circle came in as 4
lines and 1 arc, 60 x 40 mm (1 524 x 1 016 mm read in inches), and
extruded 10 mm to 23 214.6 mm³ (hand 24 000 - 785.4).

---

### `load_part`

Open a part (.sldprt) from disk and make it the active document.

**Prerequisite:** SolidWorks running, valid .sldprt path

**Parameters:**

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `file_path` | `str` | ✅ | `` | Full path to the .sldprt file |

**Sample call:**

```json
{
  "file_path": "C:\\Temp\\mcp_demo\\part.sldprt"
}
```

---

### `list_references` / `replace_reference`

`list_references` lists the files an assembly, drawing or part on disk
references (open or closed), each flagged `missing` when the file is not
there. `replace_reference` points a closed assembly or drawing at another
file of the same type in place of one it references: a moved or renamed
part, or a swap. Close the document first (`close_model`).

```json
{"document_path": "C:/work/frame.SLDASM"}
{"document_path": "C:/work/frame.SLDASM",
 "old_reference": "C:/old/bracket.SLDPRT", "new_reference": "C:/work/bracket.SLDPRT"}
```

---

### `replace_references`

Close the documents you want to edit. Give one mapping per call. Use
`replacements` for individual paths or `folder_map` to move references
under a source folder to files with the same names in a destination folder.
The closest matching source folder wins. With `all_levels` on, the tool
also edits closed subassemblies. If a subassembly moves, it edits the
destination copy. Both files and folders need absolute paths.

```json
{"document_path":"C:/work/frame.SLDASM","folder_map":{"C:/src":"C:/dst"},"all_levels":true}
```

```json
{"document_path":"C:/work/frame.SLDASM","replacements":[{"old":"C:/src/A.SLDPRT","new":"C:/dst/B.SLDPRT"}]}
```

The tool checks all targets, file types and closed documents before writing.
It refuses overlapping swaps in one document. A write failure leaves earlier
changes on disk. Inspect `list_references` before retrying.

The result counts distinct replacements per document in `replaced` and lists
unmatched paths in `unchanged`. Each entry in `documents` shows the references
read back. If an open file hides a same-named target, `masked_by_open` lists
the requested change and the reported path. Close that file and check again.

---

### `load_assembly`

Open an assembly (.sldasm) from disk and make it the active document.

**Prerequisite:** SolidWorks running, valid .sldasm path

**Parameters:**

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `file_path` | `str` | ✅ | `` | Full path to the .sldasm file |

**Sample call:**

```json
{
  "file_path": "C:\\Temp\\mcp_demo\\part.sldprt"
}
```

---

### `save_part`

Save the active part in place, or as a new .sldprt with the target path checked first.

**Prerequisite:** Active Part document

**Sample call:**

```json
{}
```

---

### `save_assembly`

Save the active assembly in place, or as a new .sldasm, optionally copying the parts it uses alongside.

**Prerequisite:** Active Assembly document

Set `save_references` to save the assembly and modified open references
silently. It defaults to false. The tool checks the save flags afterward
and returns `saved_documents`. A new `file_path` changes where the assembly
is saved. Parts are saved in place. Use `include_references` separately
to copy files as last saved.

```json
{"save_references":true}
```

---

### `pack_and_go_assembly`

Copy an assembly and every part it references into one folder, with the references updated (SolidWorks Pack and Go).

Every file the assembly uses, at every level, is found on disk, copied into `target_dir`, and each copy's references are repointed to the other copies. The copy's references are then read back: every one must be a file in `target_dir`, so the copy opens with no dependency on the original locations. The originals are not changed.

Files are copied as saved: the tool refuses while one of them is open with unsaved changes, or when one is missing. Two files with the same name (from different folders) become `name_2`, `name_3` and so on.

**Prerequisite:** SolidWorks running; the assembly saved on disk. `target_dir` must be writable.

**Parameters:**

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `source_path` | `str` | ✅ | | Absolute path to the source `.sldasm` file |
| `target_dir` | `str` | ✅ | | Directory where the assembly and all referenced parts will be copied |
| `export_preview` | `bool` | — | `False` | Export an isometric PNG preview next to the copied files |
| `overwrite` | `bool` | — | `False` | Overwrite files that already exist in `target_dir` |

**Sample call:**

```json
{
  "source_path": "C:\\Projects\\robot_arm.sldasm",
  "target_dir": "C:\\Exports\\robot_arm_pkg",
  "export_preview": true
}
```

**Response fields:**

| Field | Type | Description |
|-------|------|-------------|
| `status` | `str` | `"success"` or `"error"` |
| `source_assembly` | `str` | The assembly packed |
| `target_dir` | `str` | The folder written |
| `source_files` | `list[str]` | Every file the assembly uses, the assembly first |
| `copied_files` | `list[str]` | Absolute paths of every copied file |
| `renamed` | `dict` | Original path to new file name, for files renamed to avoid a clash |
| `relinked` | `int` | References repointed in the copies |
| `references_checked` | `int` | References read back from the copies, all inside `target_dir` |
| `preview_image` | `str?` | Path to the isometric PNG preview, or `null` if export was skipped or failed |

Measured live: a saved assembly of one part used twice packs into two files, and the copy's one reference reads back inside the new folder. SOLIDWORKS' own Pack and Go object lists only the top assembly through the API (pitfall #124), so this tool does not use it.

---

### `get_solidworks_options`

Read all nine application settings in `options`. No document or arguments are required.
Save the original values before tuning performance.

### `set_solidworks_options`

Supply one or more keys in `input_data`. The tool checks each write and returns
`before` and `after` for the supplied keys. On failure, earlier changes remain.
Read the options again before restoring them.

| Key | Accepted values |
| --- | --- |
| `verification_on_rebuild` | Boolean. Disabling verification reduces rebuild checks. |
| `large_assembly_mode` | Boolean |
| `large_assembly_threshold` | 1 to 1,000,000 components |
| `lightweight_loading` | Boolean |
| `shaded_deviation` | Greater than zero and at most 1 metre. Smaller deviations give smoother shading. A setting of the active document (image quality is per document; asked of the application it reads 0): `null` with no document open, and setting it needs one. |
| `transparency_quality` | `high` or `normal` during movement |
| `automatic_drawing_rebuild` | Boolean default for automatic drawing view updates |
| `backup_copies` | 1 to 10 copies per document. The backup enable switch is separate. |
| `auto_recover_interval` | 0 to 120 in the configured interval units. Zero disables recovery. |

```json
{"input_data":{"large_assembly_mode":true,"transparency_quality":"normal"}}
```

### `list_addins`

No arguments. Each entry in `addins` gives its `name`, `clsid`, `loaded` and
`load_at_startup`. A loaded flag means SolidWorks returned an automation object.
The current user's startup choice overrides the machine default.

### `set_addin`

Copy a registered CLSID from the list. Supply `loaded` for this session,
`load_at_startup` for the current user, or both. Only unload an idle add-in.
The session change runs first and persists if the startup change fails.
Check `before` and `after`. The tool accepts no DLL path.

```json
{"input_data":{"clsid":"{F80FA0F1-B13D-11D4-944A-000629992CFE}","loaded":true}}
```

### `clear_selection`

Clear all selection marks in the active document. Whole-model exports do this automatically.
A successful call returns `selection_count` equal to zero. If items remain selected,
finish the active command and retry before exporting.

**Parameters:** none

**Sample call:**

```json
{}
```

---

### `list_unsaved_documents`

Check for work to save before closing files or restarting SolidWorks. This read-only
call leaves the active document and selection alone.

**Parameters:** none

**Sample call:**

```json
{}
```

**Response fields:**

| Field | Description |
|-------|-------------|
| `documents` | Modified or never-saved files. Each has a `title`, `type`, `path`, `modified` and `never_saved`. An empty path means the document has never been saved. |
| `count` | Number of documents in the list. |
| `open_count` | All open documents, including clean files. |

---

### `get_solidworks_health`

Check the running session before starting a large job. This read-only snapshot
does not dismiss existing dialogs. A blocked COM call can delay the check itself.

**Parameters:** none

**Sample call:**

```json
{}
```

**Response fields:**

| Field | Description |
|-------|-------------|
| `pid`, `revision` | SolidWorks process ID and revision. |
| `working_set_mb`, `private_mb` | Resident and private memory in MB (1,048,576 bytes each). Unavailable readings are null. |
| `responding`, `response_ms` | Whether SolidWorks answered and how long the revision call took. If the probe fails, the error includes these fields in `data`. |
| `open_count`, `modified_count` | Open documents and those flagged as changed. A new blank file can have no changes. |
| `active_document` | Active title, or null if no document is active. |
| `dialog_open` | Whether this process has a modal dialog. Null if the process is unknown. |
| `warnings` | Advice for a dialog, a response of at least one second, memory of at least 8 GB or missing memory readings. |

---

### `restart_solidworks`

Close SolidWorks, start it again, reconnect and reopen the documents that had a
window (the active one last). Use it when SolidWorks has slowed down or stopped
answering. Refused while any document is unsaved or was never saved (the error
lists them in `data.unsaved`), and while another SolidWorks process runs (the
server could reach only that one afterwards). A SolidWorks that has not exited
60 s after closing is ended; nothing unsaved can be lost. If another program
starts SolidWorks first, that copy is used. Takes about 45 s.

**Parameters:**

| Field | Type | Description |
|-------|------|-------------|
| `reopen` | bool | Reopen the documents (default true). |
| `timeout_seconds` | number | Limit for closing and starting again, 30 to 1800 (default 300). |

**Sample call:**

```json
{}
```

**Response fields:**

| Field | Description |
|-------|-------------|
| `old_pid`, `new_pid` | The process before and after. |
| `seconds` | Time the restart took. |
| `documents_before` | Documents open before, including parts loaded only by an assembly. |
| `reopened`, `failed` | Documents reopened, and those that failed with the error. |
| `active_document` | The reopened active document, or null. |
| `forced_close` | True when SolidWorks had to be ended after closing hung. |
| `started_by_another_client` | True when another program started SolidWorks first and that copy was used. |

---

### `reset_circuit_breaker`

Let calls through again to operations the server paused after repeated failures.

Use it when a tool returns `error_type: circuit_open` and you have fixed what made the calls fail (a missing sketch, a wrong reference): without a reset, the operation stays paused until its timeout. Resetting does not fix the cause; a call that fails again counts towards a new pause. Changes: only the server's own state; no SolidWorks document is touched. Returns: `data` with `reset`, the operations that were paused (empty when none were).

**Prerequisite:** None; it changes only the server's own state

**Parameters:**

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `operation` | `str?` | — | `None` | The operation to reset, as named in the circuit_open error (e.g. create_extrusion); leave it out to reset every operation |

**Sample call:**

```json
{
  "operation": "create_extrusion"
}
```

---

### `list_open_documents`

List every document open in SolidWorks and say which one is active.

**Prerequisite:** SolidWorks running

**Parameters:** none

**Sample call:**

```json
{}
```

**Response fields:**

| Field | Type | Description |
|-------|------|-------------|
| `status` | `str` | `"success"` or `"error"` |
| `documents` | `list[dict]` | One `{title, path, type, is_active}` entry per open document |
| `count` | `int` | Number of open documents |

---

### `activate_document`

Make an already-open document the active one, so the next tools act on it.

**Prerequisite:** The target document is already open

**Parameters:**

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `title_or_path` | `str` | ✅ | `` | Window title, full path, or bare file name of an open document |

**Sample call:**

```json
{
  "title_or_path": "bracket.SLDPRT"
}
```

---

### `get_selected_entities`

Describe the faces, edges and vertices selected in the SolidWorks window right now.

**Prerequisite:** Active document with at least one entity selected in the SolidWorks UI (returns an empty list otherwise)

**Parameters:** none

**Sample call:**

```json
{}
```

**Response fields:**

| Field | Type | Description |
|-------|------|-------------|
| `status` | `str` | `"success"` or `"error"` |
| `entities` | `list[dict]` | One descriptor per selected entity — `type` (`FACE`/`EDGE`/`VERTEX`) plus type-specific fields (`bounding_box_mm`/`center_mm`/`area_mm2`/`normal` for faces, `start_mm`/`end_mm`/`length_mm` for edges, `point_mm` for vertices). In an assembly, an entity on a component also has `component`, the component's name (`block-1`) |
| `count` | `int` | Number of selected entities |

---

### `save_body_as_part`

Save one solid body of the active multibody part as a new part file (Insert > Features > Save Bodies).

**Prerequisite:** Active multibody part

**Parameters:**

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `body_name` | `str` | ✅ | `` | Name of a solid body in the active part, e.g. 'Boss-Extrude1' |
| `file_path` | `str` | ✅ | `` | Absolute path for the new .sldprt (parent directory must exist) |

**Sample call:**

```json
{
  "body_name": "Boss-Extrude1",
  "file_path": "C:\parts\bracket_body.sldprt"
}
```

---
