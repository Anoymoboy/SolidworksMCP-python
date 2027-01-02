# Errors and limits

## Reading an error

Every failed call returns `status: "error"`, a `message`, an `error_type`
and a `hint`; some carry `data` with details. Act on `error_type`:

| `error_type` | What to do |
| --- | --- |
| `no_active_document` | Open or create one (`open_model`, `create_part`), or `activate_document`. |
| `document_conflict` | Someone switched, opened or closed a document in the SolidWorks window. Nothing was done. Ask the user which document they mean if it isn't clear, call `activate_document` with it (`open_model` if it was closed), then repeat the call. |
| `session_busy` | Another client is using the same SolidWorks. Nothing was done. Wait (a solve takes minutes), then repeat the call. Don't restart SolidWorks for it. |
| `document_still_open` | `close_model` or a save over an open file did not close it: SolidWorks or an add-in asks something. Ask the user to answer it in the SolidWorks window, then repeat the call. |
| `no_active_sketch` | `create_sketch` first. |
| `wrong_document_type` | The active document is the wrong kind (a drawing tool on a part); switch with `activate_document`. |
| `not_found` | A name or path is wrong. List what exists (`list_features`, `list_components`, `list_drawing_views`, `list_open_documents`) and retry with the exact name. |
| `save_failed` | Nothing was written; the document is still open with its changes. Read-only, locked or never-saved file: `save_as` with a new `file_path`. Another open document at that path: save or close it first. |
| `feature_not_built` | SolidWorks accepted the call but built nothing: the sketch isn't closed, the cut misses the body, the depth is wrong. Change the input, don't repeat the call. |
| `not_supported` | The tool can't run yet. Use the one its description names. |
| `circuit_open` | Calls are paused after repeated failures. Fix the cause (for example, close and draw the sketch again), then call `reset_circuit_breaker` with the operation, or wait out the timeout, and retry. |
| `solidworks_unavailable` | SolidWorks closed or crashed. Tell the user; they restart it. |
| `results_outdated` | The geometry changed after the solve, so the old results were not returned. `run_study` (or `run_flow_project`), then read them. A fatigue study: its static study first. |
| `not_measured` | SolidWorks gave no count or did not take an option of the check. Don't report 0 or clear: `rebuild_model`, look for missing or lightweight components, and check again. |
| `dialog_waited` | SolidWorks asked a question and the call waited until a person answered it. The server never answers one. If a call hangs, ask the user to look for a dialog in SolidWorks. Afterwards check the model (`rebuild_model`, `list_features`), then avoid the option that brings up the dialog or ask the user to do that step. |
| `rate_limited` | Too many calls in a minute over HTTP. The tool did not run; wait a minute, then repeat the call. |
| `com_member_not_found`, `com_type_mismatch`, `com_wrong_thread` | A server problem, not a modelling one. Stop and tell the user the tool, the arguments and the message. |

Don't retry the same call unchanged: if it failed once with the same input,
it will again.

Read `warning` on a success too. It names input fields the tool does not
have (also listed in `ignored_fields`), so the default was used instead, and
SolidWorks dialogs that came up during the call, whose answer may have undone
the step.

## Recovering

- `rebuild_model` rebuilds and, when features fail, returns an error whose
  `data.errors` names each failing feature, what it depends on and a `hint`.
- `undo` steps back one or more operations; its reply says whether the
  feature tree changed.
- `suppress_feature` turns off a feature without deleting it;
  `delete_feature` removes it and its dependents.
- `get_model_info` and `list_features` show where the model stands now.

## Tools that can't run yet

10 tools are registered but nothing implements them (support level
`planned`). Their description says "Not available yet"; every call returns
`not_supported`. They are the batch and template tools
(`batch_process_files`, `batch_file_operations`, `create_template`,
`list_template_library`, `manage_file_properties`), the drafting-standard
checks (`check_drawing_standards`, `check_drawing_compliance`,
`analyze_drawing_comprehensive`, `generate_drawing_report`), and
`add_annotation`. Each description names what to use today.

## Known faults and how to work around them

| Fault | Workaround |
| --- | --- |
| `create_extrusion` and `create_revolve` ignore `sketch_name` (and the revolve `axis_entity`): they use the sketch closed last. | Call them straight after `exit_sketch` on the right sketch; put the revolve axis in that sketch with `add_centerline`. |
| `create_sketch` echoes a `sketch_name` you pass instead of SolidWorks' name. | Don't pass `sketch_name`; use the name in the reply. |
| `add_hole` offers ISO sizes only, and only the ends checked live: simple through or blind, counterbore and countersink through, tapped blind. | For ANSI sizes or a blind counterbore, sketch the profile and `create_revolve` a cut, or use VBA. |
| `split_body` splits with a reference plane only. | Make a plane with `create_reference_plane` where the cut goes. |
| A new drawing is 2:1, and a view placed without `scale` follows it. | Place the views, then `update_sheet_format` (or `set_sheet_scale`) with the scale; the views follow. |
| `add_dimension` and `add_hole_callout` can't pick edges in a detail view. | Dimension the feature in the detail's parent view. |
| `create_part` ignores `material`; `create_assembly` ignores `components`; `create_drawing` ignores `model_path` and `sheet_format`. | `set_material` after the first feature; `insert_component` for each part; `create_drawing_view` or `generate_drawing_package` for views. |
| `create_technical_drawing` ignores its template, sheet size, title and output path. | `generate_drawing_package` for a complete drawing. |
| `delete_feature`'s message may not mention the dependents it also removed. | `list_features` afterwards. |
| The `export_*` file tools take the format from the file extension; `format_type` is optional and `options` is ignored. | Name the file with the right extension. |
| `check_interference` ignores `include_hidden`. | Show the components you want checked. |
| `execute_macro` runs a macro once, whatever `repeat_count` says, and runs only binary `.swp` files. | Call it again for a repeat. |
| `add_mate` can't mate edges or vertices, only planes, axes and faces. | Mate the faces that meet at the edge. |
| `trim_extend_members` refuses "end_trim" and `boundary: face` (SOLIDWORKS' End Trim changes nothing through the API). | `trim_members_to_plane` at the face, with `extend: true` and `gap_mm` for a weld gap. |
| A structural member has one pierce point for all its groups. | Members needing different pierce points go in separate `add_structural_member` calls. |
| A weldment saved with automatic cut list off has no cut list folders. | `manage_cut_list` with `automatic: true`. |
