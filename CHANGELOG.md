# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

> Version history splits in two: the `3.x` entries at the bottom are the
> original TypeScript/winax implementation. The project is now a Python +
> pywin32 MCP server and restarted its own versioning at `1.0.0`; `1.x`
> entries are the current line.

## [Unreleased]

The next five sections come from one health check of the whole project. Most
fixes that touch SolidWorks were tried in SolidWorks 2025 SP5.

### Security

- `list_references` no longer contacts other computers named inside a CAD
  file; such references are listed with `network_path`.

- Running the tests no longer reads the developer's GitHub login. The smoke
  tests that call a language model took it from `gh auth token` and sent it to
  GitHub Models; they now run only with `ANTHROPIC_API_KEY` set.

- Remote and hybrid mode need an API key, also on localhost. Set
  `SOLIDWORKS_MCP_API_KEY` (16 characters or more) and send it as
  `Authorization: Bearer <key>`; without one the server says how to set it and
  stops. The server also checks the `Host` and `Origin` headers
  (`SOLIDWORKS_MCP_ALLOWED_HOSTS`, `SOLIDWORKS_MCP_CORS_ORIGINS`) and limits
  tool calls per minute and key (error type `rate_limited`).

- Tracebacks in every log no longer print variable values, which could include
  keys and private paths.

- Exported 3MF and AMF files are read back with `defusedxml`; a file with XML
  entity declarations is refused.

- Text you pass to the VBA generators (names, paths, property values) is
  escaped, so a quote or a line break can no longer become code.

- `scripts/run-ci-local.ps1` no longer passes your GitHub token into the
  container.

### Changed

- The server runs on FastMCP 4 and version 2 of the MCP SDK. Clients that use
  the older connection handshake keep working. Run the installer again, or
  `uv sync`, to get the new packages.

- `pack_and_go_assembly` never writes over one of the assembly's own files,
  and its preview only pictures the packed assembly. The preview is now off
  unless `export_preview` is set.

- `import_model` and `import_dxf` refuse a `save_as` file that already exists
  unless the new `overwrite` option is on.

- The plane names `XY` and `XZ` were swapped. `XY` is now the Front plane,
  `XZ` the Top plane and `YZ` the Right plane, in any capitalisation. Scripts
  that relied on the old mapping need to swap them.

- `create_drawing_view` and `add_drawing_view` apply `scale` (a ratio such as
  "1:2" or a number such as 0.5) and return the scale read back from the view,
  with new `scale_ratio` and `uses_sheet_scale` fields. Without `scale` the
  view follows the sheet; the old default of 1.0 is gone.

- `add_note` applies `font_size` and returns the size read back; without one
  the note keeps the document's own text size (the old default was 12, and it
  was never applied).

- `add_note` no longer lists `leader_attachment`, which never did anything;
  sending it is now an error that names the tools that attach to an edge.

- Releases are published on GitHub only; the PyPI and MCP registry steps and
  `server.json` are gone.

### Removed

- The leftover backend of the old web dashboard (`solidworks_mcp.ui`), with
  `scripts/run-ui.ps1`, `dev-commands.ps1 dev-ui`, the `ui` extra and the page
  about local models. Its web page was already gone, the MCP server never used
  it, and its default AI model came from GitHub Models, which GitHub shut down
  in July 2026.

- `--github-models` and `--github-model` of `solidworks_mcp.agents.smoke_test`,
  for the same reason. Use `--anthropic` or `--model openai:...` with your key.

- The `security_level` setting and the settings for PDM, SQL, database, cache
  folder, state file, audit log and worker processes. None of them did
  anything. Every client can use every tool; the documentation now says so.

- `scripts/install-windows.ps1`, which was broken and could damage VS Code's
  `mcp.json`; use `install.ps1`.

### Added

- `SOLIDWORKS_MCP_ENABLE_MACRO_RECORDING=false`,
  `SOLIDWORKS_MCP_ENABLE_DESIGN_TABLES=false` and
  `SOLIDWORKS_MCP_ENABLE_ANALYSIS_TOOLS=false` leave the macro, design table,
  or analysis, simulation and motion tools out. They were ignored before.

- A reply names input fields the tool does not have, in `ignored_fields` and
  `warning`, with the closest real name. A misspelled field used to give the
  default result with plain success. Tools that take a free-form dictionary
  are not covered.

- `run_study` recovers when SOLIDWORKS' solver stops working in the middle of
  a study. It used to wait forever. After 60 seconds without progress
  (`SOLIDWORKS_MCP_SOLVER_STALL_SECONDS`; 0 turns it off) the solver program is
  ended and the study started once more, with `solver_restarted` in the reply.
  When SOLIDWORKS stops on a locked solver file and closes, the error says that
  it is a known SOLIDWORKS fault and what to do next.

- The server logs a warning for a `SOLIDWORKS_MCP_` variable it does not know.
  List settings accept comma-separated values.

### Fixed

**Files and documents**

- The live tests, the drain script of `dev-test-combined` and three tutorial
  scripts closed every open document without saving, also your own. The tests
  now close only what they opened; the scripts leave unsaved work open.

- Exports and conversions:

  - `export_stl` failed for an assembly and left one STL per component beside
    the target. It now writes one file with all components, and so do
    `convert_file_format` and `batch_export`. The STL preferences are put back, also
    after a failed save. The reply has the mesh's `bounding_box_mm`, `min_mm` and
    `max_mm`: SolidWorks may move a mesh into positive space.
  - `export_3mf` read each mesh in the file once, at the origin. It now applies the
    file's transforms and counts repeated parts, so the numbers are those of the
    whole assembly; `instances`, `min_mm` and `max_mm` are new. A file with an unknown
    unit, bad coordinates or triangles, or geometry it cannot read is an error.
  - `convert_file_format` and `batch_export` closed whatever document was active
    after the export, which could be your own. They now close only the file they
    opened, and go back to your document also when the export fails. What could
    not be closed or made active again is reported (`warnings`). A file that
    somebody changed meanwhile stays open.
  - An export that SolidWorks reports an error for no longer replaces the
    earlier file, even if something was written.
  - Whole-document exports now ask SolidWorks to save silently.

- Two clients on one SolidWorks no longer get in each other's way:

  - One call at a time runs in a SolidWorks process. A call of a second client
    waits up to 30 s, then does nothing and returns the new error type
    `session_busy`. `restart_solidworks` also waits for the other client.
  - The stuck-solver watch ended any `STAR.exe` that started during a solve, and
    every running one when its first look failed. It now ends only a solver
    started by the SolidWorks that runs the study.
  - The dialog watch closed every new dialog in any SolidWorks after 15 s, also
    "Overwrite existing file?". The server now answers no question. It closes two
    messages that have only an OK button: Simulation's "Mesh information is not
    current" and its notice of a failed solve. At any other dialog the call, and
    the server with it, waits until a person answers. The log names the dialog
    after `SOLIDWORKS_MCP_DIALOG_TIMEOUT_SECONDS` and the result names it
    afterwards.

- Tools no longer mix two documents after a switch in the SolidWorks window. A
  save could go to one part and the export after it to another. When the
  document the session works on is not the active one, a tool now does nothing
  and returns the new error type `document_conflict`, which names both;
  `activate_document` picks one. `get_model_info` describes the active document
  and reports the conflict, but no longer switches the session to it. An open
  sketch and its entity ids no longer carry over to another document.

- An answer SolidWorks did not give no longer counts as a good one:

  - `verify_model` counted components and mates it could not read as 0; they
    are now unmeasured, and the verdict is `inconclusive`. `list_components`
    and `verify_configuration_poses` report an error instead of an empty list.
  - `check_interference` took a missing or negative count for "nothing
    overlaps", and skipped an option SolidWorks refused. Both are errors now
    (`not_measured`), and `not_described` counts clashes without details.
  - `validate_drawing_completeness` let a 30 degree angle stand for a missing
    30 mm length. It compares values in the same units only.
  - `get_study_results` and `probe_study_results` returned a study's old
    results after the geometry changed. They are refused now with the new error
    type `results_outdated`, also for a flow project. `geometry_since_solve`
    says `unchanged` only when the geometry was compared; otherwise it says
    `unknown`, and the message tells why. `list_studies` has it too.

- `import_dxf` leaves the imported part active. When it replaced an empty part
  while another document was open, that other document became active.

- Work is no longer lost to a save, close or restart that went wrong:

  - `save_body_as_part` reports a SolidWorks error or an empty file and keeps
    the earlier part. Half a file used to count as success. Every other export
    and import that writes a file refuses an empty one too.
  - `save_file` and `close_model` with `save` no longer take a changed file as
    proof when SolidWorks gave an error or still has unsaved changes; the
    document stays open.
  - `close_model` checks that the document closed. When an add-in's question
    keeps it open, or that cannot be found out, the error type is
    `document_still_open`.
  - Saving over a file that is open in SolidWorks closes that document only
    when SolidWorks says it has no unsaved changes.
  - `restart_solidworks` refuses when a document cannot be read, or when the
    list, the count and the active document do not agree.

- A part and an assembly with the same name are told apart. With file
  extensions hidden SolidWorks titles both alike, so `activate_document`,
  `close_model`, `open_model`, `export_image` and the sub-assembly mate tools
  could act on the wrong one and report success. They now use the full path;
  `activate_document` refuses a name that fits two open documents and lists
  them.

- Saving no longer reports success when SolidWorks refused it. `save_file`,
  `save_part` and `save_assembly` check SolidWorks' own answer, and return the
  new error type `save_failed` with the reason (read-only, locked and so on).

- `close_model` with `save` on keeps the document open when it could not be
  saved, or was never saved, instead of closing it and losing the work.

- `save_as` honours `overwrite`: a file already there is refused unless it is
  the document's own or `overwrite` is on. It also no longer closes another
  open document that has unsaved changes.

- Exports, `export_image`, `print_document` and `save_body_as_part` keep the
  earlier file when the new one cannot be written, and say `replaced_existing`
  when they replaced one.

- SolidWorks' warning about low memory no longer blocks the server: it is
  closed (as No) after 15 s like other unanswered dialogs. It was not
  recognised, because SolidWorks keeps its main window enabled behind it.

- `save_body_as_part` keeps the part active, so bodies can be saved one after
  another. SolidWorks makes a new, unsaved assembly during the call and switched
  to it, and every later call worked on that assembly.

- Exports check the file extension first, so `export_step` can no longer write
  over a `.sldprt`, and they fail when SolidWorks wrote nothing (for example a
  DWG from a part).

- `export_image` honours `orientation`, and refuses an unknown view or a
  `model_path` that is not the active document instead of picturing something
  else.

- `batch_export` gives a part and an assembly with the same name a file each;
  before, the second replaced the first. The new `renamed` field lists them.

- `pack_and_go_assembly` and `list_references` report an error when SolidWorks
  cannot read the references, instead of saying there are none.

**Measuring**

- `set_material` and `remove_material` work right after
  `get_body_mass_properties`. SolidWorks ignored the change while the measured
  body was still selected.

- `set_dimension` reads the value back: a dimension that did not change
  (driven by an equation or a design table, or a reference dimension) is now
  an error that names the equation, instead of a success. The reply holds the
  old value and the value read back.

- `get_dimension` and `set_dimension` use degrees for an angle and a plain
  number for a count of instances, also per configuration; before, an angle
  was read and set as if it were millimetres. `list_model_dimensions` gives
  each dimension's `type`.

- `set_dimension` refuses a `units` value it does not apply (such as `in`)
  instead of setting millimetres and echoing the unit back.

- `get_material_properties`, `analyze_geometry` and the drawing analysis tools
  always read the open document; answers up to a minute old could be returned
  after a change.

- `check_interference` refuses a component name the assembly does not have and
  lists the names; before, it reported a clean result. A sub-assembly name
  covers the parts inside it, case is ignored, and it says so when SolidWorks
  does not describe every clash it found.

- `sweep_mate` and `measure_clearance` count clashes with parts inside a
  sub-assembly.

- `edit_mate` checks that the new distance or angle took effect when no
  `configurations` are given; a refused value is an error and the mate stays
  as it was.

- Moments of inertia are labelled kg·m² (the values always were), Ixz and Iyz
  are no longer swapped, and values SolidWorks does not give are null instead
  of zero.

- `verify_model` can measure an assembly's volume where the mass-property call
  used to fail, and no longer explains a wrong assembly mass as a missing
  material.

- `get_component_mass_properties` and `get_body_mass_properties` leave the
  whole model selected for later mass readings, so that a mass override or STL
  volume check does not measure only the last component or body.

- `set_material` reports the library the part's material really comes from,
  and is an error when the part kept a material of the same name from another
  library.

**Modeling**

- `create_extrusion` refuses a thin wall whose `draft_angle` would taper it
  away before the depth asked for; SolidWorks stopped the wall short and said
  nothing.

- `create_sketch` never opens on a different plane from the one you named. An
  unknown or mistyped name is now an error that lists the document's planes;
  before, the sketch silently went on another plane.

- `construction: true` on `add_line`, `add_circle` and `add_rectangle` now
  really makes construction geometry; before, it was ignored while the reply
  said it was on.

- `add_rectangle` returns `sides`, an ID for each of its four lines, so a side
  can be dimensioned or constrained.

- `add_sketch_dimension` is an error when SolidWorks refuses the value or
  keeps another size; before, it reported the value you asked for.

- `draft_angle` on `create_extrusion` and `create_cut_extrude` is no longer
  ignored. The draft is read back, `draft_outward` says which way the walls
  lean, and a feature built without its draft is removed and reported as an
  error.

- `create_cut_extrude` refuses an `end_condition` it cannot make and lists the
  ones it can, instead of making a blind cut. It also refuses
  `both_directions` with a blind cut, and reports the `end_condition` it used.

- `create_revolve` on SolidWorks 2025 returns the real name of the new
  feature, and is an error when nothing was built.

- `create_revolve` with `thin_feature` needs a `thin_thickness`; without one
  it used to build a solid.

- `add_fillet` on SolidWorks 2025 and later returns the fillet's real name
  (such as `Fillet1`), or null if it cannot be read, instead of always
  `Fillet`.

- `mirror_feature` and `pattern_circular` no longer report failure for a small
  feature on a large part. When they really change nothing, the empty feature
  is removed again.

- `sketch_convert_entities` and `create_reference_point` find the face or edge
  at the point you give even when another one is in front of it in the view.

- `add_sketched_bend` and `add_jog` check that the fixed face they picked is
  the one at your point, and ask for another view if it is hidden.

- `pierce_point` on `add_structural_member` works for profiles with arcs, such
  as pipe, rounded tube and angle. If a new member cannot be pierced, it is
  removed instead of being left behind.

**Drawings**

- `crop_view` crops around the point you give. The circle was drawn in the
  wrong coordinates and could land off the part while the reply said the view
  was cropped.

- `update_sheet_format` keeps the format file, with its border and title
  block, of a custom-size sheet when only the scale or projection changes, and
  returns an error if SolidWorks drops the format file.

- Drawing dimensions are reported in mm or degrees whatever the document
  units; an inch drawing used to report inches labelled mm. `text` still shows
  what the drawing shows.

- `add_gtol` and `insert_bom_table` refuse half a position or attachment
  instead of ignoring it and placing the frame or table elsewhere.

- `generate_drawing_package` returns an error when the model or the finished
  drawing could not be saved, and names any other failed step in its message
  and in `failed_steps`. `properties_written` lists only properties that were
  written.

- `generate_drawing_package` refuses a `drawing_number` (or a `revision` used
  in the file name) that contains a folder, a drive or a character a file name
  cannot hold, so its files always stay in `output_dir`.

**Simulation**

- `add_load` and `add_thermal_load` put the total you give on the faces,
  however many there are. A force, a torque or heat power on two faces was
  applied to each in full, so a study carried twice the load. The reply adds
  `value_per_face`. Results from earlier studies with one such load on several
  faces should be run again.

- `run_study` meshes again when a hole or other feature only moved, and when
  an assembly component moved or changed. Before, it compared only the part's
  volume, body count and size, and could solve the old shape. The new reply
  field `mesh_compared` is false when the mesh was made outside the session
  and could not be checked.

- `set_study_material` no longer removes mesh controls, beam or truss
  settings, or fatigue events without saying so. When giving a study without
  fixtures or loads its material would remove them, the call is refused and
  nothing is changed. The reply says `study_recreated`.

- `add_mesh_control` and `probe_study_results` check against the element size
  the study was meshed with, not SOLIDWORKS' default size. A valid control on
  a coarse mesh is no longer refused, and one larger than a fine mesh is no
  longer accepted.

- `probe_study_results` refuses thermal and fatigue studies, and points
  SOLIDWORKS returns no value for. Before, it replied success with empty
  values.

- `create_motion_study` on an existing study keeps its gravity and refuses a
  different one. Before, it could reply that gravity was off while the study
  still had it, or add a second gravity.

- Reading an `.xlsx` gauge table stops with a clear error when the workbook
  expands to more than 20 MB.

**Server**

- Remote and hybrid mode (`--mode remote`) start again; they always failed
  with "Already running asyncio in this thread". The address is
  `http://<host>:<port>/mcp`.

- The server no longer starts with `enable_connection_pooling` (or
  `connection_pooling`) on for a real SolidWorks, and says why. Every slot of the
  pool was the same connection, so nothing ran in parallel and one failed call
  disconnected them all. It was off by default. The two `start_local_server`
  scripts no longer turn it on.

- The server starts when the path of its log file has braces in it. They are
  always literal now: `{time}` in `log_file` is no longer filled in.

- `create_cut_extrude` accepts `reverse`, like `create_extrusion`; it was
  ignored.

- When a call waited at a SolidWorks dialog, the tool's reply
  says so in `warning`. Before, the tool reported plain success.

- If SolidWorks was still loading when the server started, or
  `restart_solidworks` timed out, the next call that needs SolidWorks attaches
  to it. Before, the server had to be restarted. It never starts SolidWorks by
  itself for this.

- The start-up log no longer says it continues with the mock adapter when
  SolidWorks is not connected.

- `execute_macro` refuses a text file named .swp or .swb instead of leaving
  SolidWorks on a "Cannot open" dialog. `proc_name` is now a documented input.

- `USE_MOCK_SOLIDWORKS=true` selects the mock adapter.

- `SOLIDWORKS_MCP_HOST` and `SOLIDWORKS_MCP_PORT` are no longer replaced by
  the defaults of `--host` and `--port`, and the `enable_circuit_breaker`,
  `enable_connection_pooling`, `connection_pool_size` and
  `enable_rate_limiting` settings are no longer overwritten by their aliases.
  Environment variables now also apply on top of a JSON config file.

- `SOLIDWORKS_MCP_ENABLE_DB_LOGGING=true` records each tool call and its
  result, as documented.

**Setup, VBA and docs**

- `setup` takes a SolidWorks year for installed only when that release's type
  library is there. It went by registry keys that can stay behind, and could
  write `--year 2026` on a PC with only 2025. Run `setup` again to correct an entry.

- The skill's page says how to refresh an installed copy and which folder
  Codex reads.

- The `generate_vba_*` tools now write valid VBA: no comments after a line
  continuation, objects assigned with `Set`, and complete argument lists. They
  are marked beta until the macros have been compiled in SolidWorks.

- The `generate_vba_*` tools write every option they accept into the macro, or
  refuse it and name the tool to use instead. Before, several options were
  silently ignored.

- `generate_vba_code` no longer hides errors with `On Error Resume Next`, and
  its macro says that it is only a template and changed nothing.

- `create_extrusion` refuses `direction: "cut"`, which used to add material,
  and points to `create_cut_extrude`. The built-in help says the same.

- `solidworks-mcp setup` no longer writes a client entry that would download
  the original project's PyPI package. Run from uv's cache, it changes nothing
  and points to `install.ps1`.

- `solidworks-mcp setup` works when Claude Code was installed with npm
  (`claude.cmd`), and gives the command to run by hand if Claude Code can't be
  started.

- The installation, quick start, Claude Code and VS Code guides and the
  Spanish README install this repository with `install.ps1` instead of `uvx
  solidworks-mcp-python`.

- The tools overview no longer describes tools and read-only security profiles
  that don't exist, and a test checks the tool names in the README and guides.

- The logging guide gives the variable the server reads,
  `SOLIDWORKS_MCP_DB_LOGGING`, and explains which run id to look up.

- The packaged agent skill no longer sends agents to VBA for shells and face
  mates, says that cuts can be patterned, and lists flow, heat transfer and
  transient thermal as available.

- The quick-start bracket example cuts its two holes and stops with an error
  if a step fails; the U-joint tutorial's sketch axes have the right signs.

- Mock-mode troubleshooting says to remove `--mock` instead of adding
  `--real`, an option the server doesn't have.

- Tool counts in the README and guides add up to the 381 registered tools.

- The tool catalog has a section for each of the 381 tools (18 had none), with
  the inputs each one really takes. A test keeps it so.

### Added

- A bench vise demo: an agent builds eight parts (a cast body, a sliding
  jaw, serrated jaw plates, a lead screw with a cut thread, a handle, its
  knob, a pin and a screw), checks the body under the clamping force,
  assembles them with sixteen mates, sweeps the jaw over its travel, saves
  open and closed poses, and makes an exploded view, a cut-away, a STEP file
  and two drawings (`scripts/demo_bench_vise.py`, recorded at the top of the
  README and on the Demos page).

- `create_cut_sweep` takes a curve as its path as well as a sketch: a helix,
  a 3D sketch, a composite or projected curve. A profile swept along a helix
  cuts a real thread.

- `sweep_mate` takes `count_contact`. Set it false for parts that touch
  while they move (a slide on its way, a screw in its nut): only overlaps
  count as collisions. The reply says which was used (`contact_counted`).

- `add_mate` returns the new mate's name (`mate.name`), the name
  `edit_mate`, `sweep_mate` and `delete_mate` take.

- Demo recordings: `make_demo_gif.py --min-frame` leaves out frames closer
  together than a given playback time, so a long build makes a GIF of a
  reasonable size. The recorder skips a grab while another program's window
  lies over SolidWorks, so a recording never shows what else was on the
  screen, and it takes its first frame at the right scale on a scaled
  display.

- A shelf bracket demo: an agent models a wall bracket, runs a static study,
  adds a gusset when the first design fails, steps the plate down through
  the stock gauges until one fails, checks the lightest pass for buckling and
  draws it (`scripts/demo_shelf_bracket.py`, recorded on the Demos page and
  in the README).

- `create_boundary_boss` adds material between profiles and `create_boundary_cut`
  removes it. Both report each solid body’s volume and the signed change in total volume.

- `get_selected_entities` names the component each selected entity sits on
  in an assembly (`component`).

- `create_mold_cavity` cuts assembly cores into a mold part with optional
  uniform scaling. It reports the feature name and the change in volume.

- `add_parabola` draws a parabolic arc in a 2D sketch from its focus, apex
  and endpoints. It returns the segment ID, coordinates and length in mm.

- `create_route` builds a cable harness from a connector and waypoints in
  a saved assembly. Set `end_component` to finish at a second connector
  already in the assembly. `list_routes` reads lengths, bend radii and wire
  endpoints, and lists piping and tubing routes too; `create_route` refuses
  those.

- `trace_motion_point` follows a component point through a solved motion
  study. It reports the assembly path, length, bounds and optional maximum
  distance from a reference point.
- `insert_components` places up to 100 components, rebuilds once and reads
  back their origins. A failed batch reports the components it kept.
- `add_mate`, `list_mates` and `delete_mate` accept a `subassembly` instance.
  Adding or deleting a mate saves the child and rebuilds the parent.
- Move one drawing annotation by sheet coordinates and read both positions.
  Filter model dimensions by owner or drawing mark. Set each arc end of a
  linear drawing dimension to the center, nearest point or farthest point.
- Read and change nine SolidWorks settings with `get_solidworks_options` and
  `set_solidworks_options`. Inspect installed add-ins with `list_addins` and
  change their current or startup state with `set_addin`.
- `restart_solidworks` closes SolidWorks, starts it again, reconnects and
  reopens the open documents. It refuses while anything is unsaved or a
  second SolidWorks runs, and ends a SolidWorks stuck while closing.
- `get_study_results` compares peak solid von Mises stress with a supplied
  strength for the study and each assembly component. It explains a missing
  automatic factor and reports a tensile comparison for parts without yield data.
- `validate_export` checks STEP, IGES and Parasolid body counts and volume.
  It checks STL volume directly from the triangles.
- `import_model` reports solid and surface counts, volume and load problems.
  Choose part bodies by name or index to keep only those bodies.

### Fixed

- A fresh install with `uv` (what `install.ps1` uses when it is on the PATH)
  gave a server that stopped at start with `No module named
  'fastmcp.tools.tool'`: nothing kept fastmcp below 4 or mcp below 2. Both are
  capped now, and CI runs the installer and starts the server.

- The CI job that checks dependencies for known vulnerabilities never ran its
  check: a wrong option made pip-audit stop, and the pipe after it hid that. It
  checks now and can fail. The vulnerable packages it and Trivy name are
  updated (docutils, transformers, filelock, wcmatch, pydantic-ai-slim).
  Unused `doc8`, which held docutils back, is gone from the dev extra.

- CI jobs hold only the permissions they use, third-party actions are pinned
  to commits, and the nightly self-hosted workflow left from the Node.js
  version (it could never run) is removed.

- The README says which SolidWorks release the project was tested on:
  2025 SP5 for everything added in this repository, 2026 for the tools and
  demos it started from. It said 2026 for all of it.

- The docs point at this repository: clone addresses, the issue links, the
  badges on the docs home page and the site settings named the original
  project. The install pages now say that `uvx solidworks-mcp-python`
  fetches the original project's release, and that this version installs
  from a clone.

- `add_hole` makes its holes on a flat face wherever it is. On some faces
  away from the part's origin (the side of a block standing above it) it
  made none, and said so (COM pitfall #139).

- `run_study` meshes the study again when the part has changed since its
  mesh was made (a new feature, `set_dimension`) and says so
  (`remeshed_for_new_geometry`). SOLIDWORKS could still call the old mesh
  current, so a thinned part was reported with the thicker part's stress.
  The new mesh keeps the quality, element size and mesher `mesh_study` last
  set (`mesh_settings_kept`).

- `generate_drawing_package` fits the DRAWN date into its title-block column
  and writes today's date as `2026-12-16`. The longer `16 Dec 2026` ran over
  the column's rules on both sides.

- `save_part` and `save_as` no longer close the document they are saving.
  A new part named `Bracket` saved as `Bracket.SLDPRT` was closed first, as
  if it were another document open at that path, and the save then failed.

- `export_step` and the other 3D exports refuse a drawing and say to
  activate the part or assembly. They used to report success with no file
  written.

- `generate_drawing_package` and `arrange_dimensions` place a narrow
  dimension, whose text sits beside its arrows, clear of a wider dimension
  around it: the text moves beside its other arrow and the wider dimension
  goes a row further out. A 3 mm rib inside a 40 mm width used to leave an
  overlap that failed the package.

- Simulation's "Mesh information is not current" notice, shown on each
  rebuild of a part whose study has an older mesh, is acknowledged after a
  second instead of holding the call for the full dialog timeout.

- `add_hole` drills on the face its centres lie on. It used to re-pick the
  face at the first centre along the view, so a hole on the top of an L
  bracket's arm failed and one on its underside ran down the arm instead.

- **Connecting no longer starts a second SolidWorks.** While SolidWorks was
  still loading, connect started a hidden copy that then took the
  automation registration; it now waits for the running one.
- **Model exports include the whole model by default.** A selection left by
  an extrude could silently limit a STEP file to one body. Neutral and mesh
  exports now clear the selection and report how many entities they cleared.
  Set `selected_only` to true to keep a nonempty selection.
- **add_3d_arc checks the arc it made.** Each arc's length and radius are
  read back and compared with the circle through its three points; an arc
  that differs (a robot-arm run reported arcs much longer than asked) is
  undone and the error says what SOLIDWORKS made.
- **check_interference tells overlaps apart.** Each one now has its box and
  centre in assembly space, whether it is inside one multibody part, and the
  fastener flag; `min_volume_mm3` leaves out tiny overlaps (counted in
  `below_min_volume`); the reply counts pairs between components and inside
  one. A first "Internal application error" from SOLIDWORKS is retried once.

- **Pack and Go works on the real server.** The circuit breaker and
  connection pool lacked `pack_and_go_assembly`, so every call failed; a test
  now checks both wrappers have every method the tools call. SOLIDWORKS' own
  Pack and Go object listed only the top assembly, so the tool now copies
  every file the assembly uses at every level, repoints the copies at each
  other and reads the references back. It no longer closes every open
  document when a same-named file is open.

### Added

- `fully_define_sketch` adds geometric relations and dimensions to the open
  or named sketch. It reports both definition states and the counts added.

- `export_stl` accepts coarse, fine or custom mesh settings, file units
  and binary or ASCII output. It reads back triangle count and volume.
  Set `max_volume_error_pct` to flag a poor match with the model while
  keeping the exported file.
- `clear_selection` verifies that nothing remains selected before export.
  `list_unsaved_documents` finds changed and never-saved files.
  `get_solidworks_health` reports memory, response time, document counts and modal dialogs.
- `measure_clearance` finds the nearest assembly component and reports the
  gap and closest points in mm. `sweep_mate` samples a distance or angle
  mate, checks collisions and optional gaps, then restores the mate.
  Both tools await live verification.
- `replace_references` checks a batch of file or folder changes before
  editing closed assemblies and drawings. It reports paths hidden by open files.
- `save_assembly` can now save modified open references silently with
  `save_references`. It checks the save flags and lists the saved documents.

- **Reference axis anywhere.** `create_axis` takes `through_mm` with a
  `reference`, `direction` or `to_mm`, builds the axis along a line in a
  hidden 3D sketch and reads its position back.

- **Equations from a file.** `link_equation_file` links a part's equations
  to an external .txt file and takes its values (again on each call), or
  unlinks them; `list_equations` reports the linked file.

- **Poses per configuration.** `edit_mate` takes `configurations` (`"this"`
  or names) so a mate's distance or angle can differ per configuration, and
  `verify_configuration_poses` saves, closes and reopens an assembly and
  checks every configuration comes back in its saved pose.

- **Component configurations.** `insert_component` takes `configuration`,
  and `set_component_configuration` switches the configuration of its file
  an assembly component shows; both check the name and read it back.

- **Drawing annotation edits.** `edit_drawing_annotation` changes a note's
  text, a dimension's prefix, suffix or callouts, or moves either;
  `delete_drawing_annotation` deletes one; `set_drawing_view_exploded`
  shows an assembly drawing view exploded or collapsed.
- **Motor motions.** `add_motion_motor` takes `motor_type: "linear"` (on a
  flat face, along its normal), `motion: "distance"` (a set angle or length
  over a time window, then holds) or `"oscillating"` (amplitude and
  frequency), and `relative_to` another component.
  `create_motion_study` loads the SOLIDWORKS Motion add-in when it is off.
- **Lock and limit mates.** `add_mate` takes `mate_type: "lock"` (holds two
  components together) and `min_distance`/`max_distance` or
  `min_angle`/`max_angle`, which make a distance or angle mate a limit
  mate. `list_mates` and the reply read the limits back.
- **Component placement.** `insert_component` takes `rotation` ([rx, ry, rz]
  degrees about the assembly axes) and `anchor` (`center`, SolidWorks' own
  bounding-box rule and still the default, or `origin`), and its reply reads
  the placement back. New `set_component_transform` moves and turns a
  component (the fixed one too) and says when mates hold it;
  `get_component_transform` reads origin, centre, rotation and axes.

- **Dialogs are named.** When a call waits at a SolidWorks dialog (an import
  option box, a question), the server's log names it after
  `SOLIDWORKS_MCP_DIALOG_TIMEOUT_SECONDS` (default 15) and the result names it
  and its buttons (`error_type: dialog_waited` when the step then fails). The
  server waits for a person; it closes only two known OK-only messages.
- **Codex and the ChatGPT desktop app** as setup clients (`--client codex`):
  setup writes a `[mcp_servers.solidworks]` table into
  `~/.codex/config.toml` (or `$CODEX_HOME`), which both read, with a 60 s
  start-up and 30-minute tool timeout. Only that table changes; the rest
  of the file keeps its text, comments and line endings, and an entry
  written some other way (inline) is left for the user to edit.
  `skill install --codex` puts the skill in Codex's skills folder.
- `analyze_geometry` is real (it read `not_supported` since the first
  release): `draft` gives every face's draft range against a
  `pull_direction` and a class (`positive`, `negative`, `straddle`,
  `requires_draft` under `min_draft_deg`), from the tessellation normals;
  `thickness` casts a ray inward from each face and gives its wall
  thickness and the faces under `min_thickness_mm`. Parts only. Checked
  live on a block drafted 5 degrees with a hole.
- **Tools the U-joint needed** (#209), each checked on SolidWorks 2026:
  - `add_mate` takes a face as a point on it (`face_a`, `face_b`) in that
    part's own coordinates, so a pin mates concentric in its hole;
  - `set_component_state` (new) fixes or floats a component and makes a
    sub-assembly rigid or flexible, keeping its other settings;
  - `create_reference_plane` makes planes at an angle about an `axis`, and
    from a face (`face_point`), sloped or not; `create_axis` now names the
    axis it made;
  - `add_chamfer` takes an `angle` and `flip`;
  - `create_extrusion` takes `thin_side` for thin walls, and an open
    outline makes a bent plate.
- **Every tool accepts a plain dict** (#209). A script calling a tool
  function with a dict gets the same validation as an MCP client; the
  export file tools no longer need `format_type`.

- **Support levels for every tool** (#79). Each tool is `stable` (checked
  live, no known fault), `beta` (a known fault or partial COM coverage),
  `experimental` (not yet checked live) or `planned` (not implemented),
  in one table, `tools/support_levels.py`. The level is in the tool's tags
  (`level:beta`); a beta or experimental tool's description opens with it,
  and its successful results carry it as `warning`. A check keeps the table
  in step with the code. Today: 81 stable, 24 beta, 10 experimental, 40
  planned. `tutorial_simple_hole` is now planned: its cut step fails on
  SolidWorks.
- **Progress bars and a progress page** (#79). The README opens with an
  image of the tools by level and the share of the core SolidWorks COM API
  the adapters reach (208 of 2,838 methods), counted from a committed
  snapshot of the type library. The docs site's new Progress page lists
  every tool with its level and reason, filterable by level and family.
  `python -m solidworks_mcp.progress.generate` regenerates both; a test
  fails when they're stale.

- **`reset_circuit_breaker`** (#208). Re-opens operations the server paused
  after repeated failures, all of them or one by name; the `circuit_open`
  hint now names it.

- **The U-joint demo** (#175, #207). SolidWorks' U-Joint sample, written up
  as a prompt and built by Claude Code (Opus 5.5, medium effort) in 294
  tool calls, is the top demo in the README and on the Demos page, beside
  the original. The same prompt with and without the agent skill made the
  same parts; the skill page records the comparison.
- **The monitor stand, printed.** The monitor-stand demo now shows the
  stand on the printer.

- **An agent skill for using the server** (#175). `solidworks-mcp skill
  install` puts the `solidworks-mcp` skill in Claude Code's skills folder
  (`--project` or `--dir` for others); it covers the build order, units
  (and the inputs that take metres), choosing faces and edges, checking
  results with `verify_model`, recovering from errors, the tools that don't
  work yet and the known faults. The server also serves it as
  `skill://solidworks-mcp/SKILL.md` and sends short usage instructions when
  a client connects. A test fails if the skill names a tool that is gone or
  recommends one that can't run.
- **The server takes `--year`**, the installed SolidWorks release it works
  with (`uvx solidworks-mcp-python --year 2026`). It is required for real
  SolidWorks and `setup` writes it into every client entry, from the newest
  installed release or `setup --year`. Started without it, the server logs a
  warning and uses the newest installed release, so existing entries keep
  working; rerun `solidworks-mcp-python setup` to add it.
- **Every tool carries MCP behaviour hints and a family tag.** Clients now
  see a title for each tool and whether it is read-only, destructive or
  idempotent, so they can ask before a call that deletes or overwrites.
  Each tool is also tagged with its family (`modeling`, `drawing`, ...).
  The hints live in one table, `tools/tool_hints.py`; a tool without an
  entry fails to register. A written standard for tool descriptions
  (`docs/agents/tool-description-standard.md`) and a test that checks it
  come with them; the descriptions themselves are rewritten in the next
  changes (#82).
- **Clearer descriptions for every tool.** Each of the 154 now says what
  the tool does, when to use it and which tool to use instead, what it
  needs, what it changes (or that it is read-only) and what it returns, and
  names its required inputs; the check now covers every module. The 39
  tools that no adapter implements yet say so up front ("Not available yet
  ... planned for a future release"), and inputs a tool ignores are named as
  unused. `add_drawing_view` and `create_technical_drawing` are no longer
  marked destructive: neither overwrites anything. The tool catalog pages
  carry the new summaries (#82).

### Removed

- Fifteen tools that only ever returned `not_supported` and have no
  SolidWorks API route: `start_macro_recording`, `stop_macro_recording`,
  `automation_start_macro_recording`, `automation_stop_macro_recording`,
  `analyze_macro`, `batch_execute_macros`, `optimize_macro`,
  `create_macro_library`, `execute_workflow`, `optimize_performance`,
  `extract_template`, `apply_template`, `batch_apply_template`,
  `save_to_template_library` and `tutorial_simple_hole` (use
  `sketch_tutorial_simple_hole`). Recorded macros still run through
  `execute_macro`.

### Fixed

- **Gaps the robot-arm runs hit.**
  - `create_part` and `create_assembly` name the new document (`name` used
    to be ignored: parts stayed `Part12`).
  - `import_dxf` right after `create_part` closes that empty part and gives
    the import its name (`replaced_part`), instead of leaving it open
    beside the import; SolidWorks only imports into a new document.
  - `create_extrusion` extrudes the sketch `sketch_name` names, now
    optional; it used to extrude the sketch closed last whatever the name.
    An unknown name is `not_found` and lists the part's sketches.
  - A rebuild that fails on the Equations folder lists each equation that
    names a deleted dimension or an undefined variable
    (`broken_equations`) and names them in the hint.
  - A call that fails because SolidWorks crashed mid-call (seen as
    "OpenDoc6 returned nothing") now says SolidWorks stopped and
    reconnects, as a disconnect error already did.
  - `auto_explode` says that SolidWorks strings a big assembly out in one
    line, and points to `add_explode_step`.
- **Results and model reads are much quicker on big models.**
  - `get_study_results` takes `reactions: false` to skip the summed reaction
    force, which SolidWorks works out at every mesh node: on a 309 000-node
    part the read took 48.3 s with it and 2.3 s without.
  - `probe_study_results` on a part reads only the face nearest each point
    instead of the whole body: 1.8 s instead of 24 s on that part, with the
    same node and values. A point inside a body still reads the body.
  - Assembly component stress reads two arrays per component, not five.
  - COM method flags are set the first time a method is used instead of for
    every method of the interface up front: `list_model_dimensions` went from
    5.4 s to 1.5 s, and every tool that walks features, faces or components
    gains the same way.
- **`get_model_info` reports whether the model needs a rebuild.**
  `rebuild_status` was always null: it was read with `GetRebuildStatus`,
  which SolidWorks does not have. It now comes from
  `Extension.NeedsRebuild2` (0 rebuilt, 1 a feature needs a rebuild, 2 a
  frozen feature does), with a `needs_rebuild` flag beside it.
- **Simulation tools work on any study of a part with several.** A study
  object goes stale once another study is fetched, and the study lookup
  fetched every study to match the name. On a part with studies A and B,
  meshing A did nothing, running it failed with `MeshNotFound (23)`, and
  its results could not be read. The lookup now fetches the study it found
  again before returning it.

- **`create_section_view` and `create_detail_view` cut where they are asked,
  at any scale.** A view's sketch has its origin at the view's position and
  is drawn at the view's scale; the cutting line and detail circle were
  sketched in sheet millimetres, so they missed the part (a missed section
  still shows the part's side, which hid it). Checked live at 1:1 and 2:3.

- `add_bolt_connector` sets the preload as an axial force. SOLIDWORKS
  treats a bolt's preload as a tightening torque unless told otherwise, so
  1000 N solved as 1000 N·m: about 1.25 MN in a 4 mm bolt. The tool now
  sets the axial type and SI units, checks them, and returns
  `preload_type: "axial"`.

- **`edit_mate` flips coincident, concentric, parallel and tangent mates**
  by their alignment (aligned / anti-aligned). SOLIDWORKS ignores
  `Flipped` on those, so a flip reported success and moved nothing. A flip
  that changes neither alignment nor side is now an error.

- **`add_fillet` on selected edges** reads the part's volume without a
  rebuild. The rebuild behind `get_mass_properties` dropped the selection
  `select_face_edges` had made, so the fillet found no edges.

- **`insert_bom_table` leaves nothing behind when it fails**: a table that
  runs off the sheet is deleted (the error says if it could not be). A table
  still pinned to the format's anchor is unpinned before it is slid onto the
  sheet, which SOLIDWORKS otherwise ignored.

- **`update_sheet_format` warns** when a scale is set on a sheet with no
  views: SOLIDWORKS rescales the sheet when its first view is placed.

- **Errors reach MCP clients as errors**: a tool's error payload now goes out
  with `isError: true`. It went out as a normal result, so a client reading
  only that flag took a failure for a success.

- **Tools whose inputs are all optional take no arguments**: `close_model`,
  `save_file`, `list_features` and 33 more accept `{}` instead of requiring
  an empty `input_data` object.

- **`create_extrusion`'s reply says what was built** (#209): the end
  condition SolidWorks used (`MidPlane` for `both_directions`), and the
  thin wall. It used to echo `direction: blind`, so an agent concluded
  `both_directions` was ignored.

- **One failed call could pause a tool for good** (#208). The server's router
  fell back to the VBA adapter, which called back into the router, so one
  failed `create_extrusion` counted as many failures and opened the circuit
  breaker at once; every retry did the same. The fallback is gone (it only
  re-ran the same COM call).
- **`check_interference` repeated an old result** (#209). Its result was
  cached for 60 seconds while components moved; it is no longer cached.

- **The live chamfer and fillet tests treat the faces they name** (#199).
  They assumed the test block's height ran along Z; it runs along Y, so they
  chamfered a side face where they meant the face with the hole, and their
  loose checks didn't notice. Points now come from the measured bounding
  box, and each test checks the removed volume against the exact value
  within 0.001 mm³ (all match to 0.0001 live). The calls that must be
  refused have their own test file.
- **An `add_chamfer` or `add_fillet` entry that selects nothing is logged
  as one warning line**, not a traceback. The error returned is unchanged.
- **The API lookup tools answer from SolidWorks' own type library** (#195).
  `lookup_api_method`, `lookup_api_interface`, `find_related_api_members`
  and `search_solidworks_api_help` used to answer from a hand-typed list of
  about 100 names, many of them wrong: `IModelDoc2.SaveBMP` was "not a
  member", and the made-up `SaveBitmapWithVariableSize` was found. They now
  cover every SolidWorks interface (497 on SolidWorks 2026), and
  `lookup_api_method` returns each member's parameters, which ones are
  outputs, its return type and a description. A name in the wrong case is
  found under its real spelling, with a note.
- **API lookups no longer rebuild the index on every call.** On a machine
  without a `Public\Documents\SOLIDWORKS <year>` folder, or with one left by
  an older release, each lookup rebuilt and rewrote the 3 MB index. Lookups
  now find the index by the type library they read, and report that
  library's year.
- **`discover_solidworks_docs` honours `include_vba: false`**, which it
  ignored.

### Changed

- **Building the API index needs SolidWorks installed, not running**, and
  never starts or calls SolidWorks. The lookups build the index themselves,
  and an index written by an older version is rebuilt automatically. Without
  a SolidWorks type library on the machine they answer "no match" and say
  why, instead of guessing.
- **`discover_solidworks_docs` no longer returns the whole index**, which is
  now megabytes. It returns a summary, the type library it read and the
  saved file. `auto_discover_if_missing` is no longer needed but is still
  accepted.
- **The docs tools' descriptions tell an agent how to use them**: what they
  need, that nothing has to be run first, what `index_status` means, and an
  example input.

## [1.5.0] - 2026-11-01

The first release on PyPI. Install with `uvx solidworks-mcp-python setup`;
nothing to clone.

### Added

- **On PyPI, GitHub Releases and the MCP Registry** as
  `solidworks-mcp-python` (`io.github.andrewbartels1/solidworks-mcp-python`
  in the registry). `uvx solidworks-mcp-python` starts the server and
  `uvx solidworks-mcp-python setup` connects your MCP clients. The PyPI page
  shows the README with its GIFs and links intact (#172).

- **Guided install: `install.ps1` and `solidworks-mcp setup`.** One script
  creates the `.venv`, installs the server and runs the setup command.
  Setup finds the installed SolidWorks versions and your MCP clients
  (Claude Desktop in all three of its config locations, Claude Code,
  VS Code, Cursor, LM Studio), checks that the server starts, and adds a
  `solidworks` entry that runs the installed `solidworks-mcp.exe` by full
  path, with no paths to type. It changes only that entry: other servers'
  entries are never shown or changed, the file is backed up first, written
  in one step and read back to check it. Older entries for this server
  (`run-mcp.ps1` and the like) are offered for removal. `--dry-run`,
  `--yes`, `--client`, `--remove`, `--replace-old` and `--mock` are
  supported. The README's install and client sections now lead with it,
  and the docs Installation page has a Troubleshooting section.
- **Demos page** in the docs: every demo GIF with what it checks, its
  prompt, its tool calls (all 58, with arguments, for the README demo) and
  the test that made it. The README's Demos section shows the GIFs in a
  grid, each linking to its entry.

GD&T on drawings (first step of #182):

- **`add_gtol`** adds a feature control frame (position, flatness,
  perpendicularity, parallelism, surface profile, concentricity) with a Ø
  zone, a material condition and up to three datums. It goes on a drawing
  dimension (the usual place for a hole's position tolerance), on an edge
  with a leader, or free on the sheet. The frame is read back, so one
  SolidWorks did not fill in is an error.
- **`add_datum_tag`** puts a datum feature symbol (A, B, C, ...) on a drawing
  edge.

Drawing layout:

- Each model dimension is kept in the view that shows most of the model's
  dimensions, so a plate sketched on Top is dimensioned in its plan rather
  than edge-on in the front view.
- A diameter or radius leader stays on its feature when its text is moved,
  and its text steps outward from the feature; a leader no longer runs
  through another dimension's text.
- The layout re-plans, from the real geometry, whatever is still in
  conflict after the first pass (up to three passes).
- `insert_bom_table` slides a table placed by the sheet's anchor back onto
  the sheet (`moved_onto_sheet`).
- Dimensions that do not touch share a row: the hole positions at each end
  of a plate sit in one row, its overall length in the next.
- A dimension's text width counts each SolidWorks code (`<MOD-DIAM>` for
  Ø) as one symbol, not as ten characters.
- `generate_drawing_package` lays the dimensions out again on the finished
  sheet, clear of each view's caption and note as drawn, before checking it.
- `add_gtol` on a dimension lays the view out again with the frame counted
  as part of that dimension, so the frame does not land on its neighbours.
- `generate_drawing_package` takes `include_bom` (assemblies): the BOM goes
  in the top of the isometric view's cell, with the isometric fitted below.
- `generate_drawing_package` draws the front, plan and side views with hidden
  lines visible (dashed), so through holes show in the front and side views;
  `hidden_lines_visible` reports each view as read back.
- A hole note with its GD&T frame may sit inside the part, near its hole on a
  short leader, when it is well inside the view and clear of every feature
  the dimensions start from; `add_gtol` tries there first. The overlap check
  allows the same and nothing else inside a view.
- Notes inside views (SolidWorks puts a caption into the active view) are
  kept clear of, as well as notes on the sheet.
- On an assembly, `generate_drawing_package` leaves the model's own
  Material property alone: a link to an assembly's material showed
  "<not specified>".
- View captions read FRONT VIEW, TOP VIEW, SIDE VIEW and ISOMETRIC VIEW
  (were FRONT ELEVATION, PLAN, SIDE ELEVATION, ISOMETRIC).
- `add_gtol` finds a part's dimension on an assembly drawing, where its name
  can carry the component (`D3@Sketch1@Demo Plate-1@...`).
- The README opens with a recorded demo: a prompt answered in 58 tool calls,
  from sketch to an assembly drawing with GD&T and a BOM.
  `tests/scripts/live_demo.ps1 -Record` records a live test (changed frames
  only, captions as each step starts) and builds a sped-up GIF.

Model verification (#173):

- **`verify_model`** checks the active part or assembly against what you
  expected, in one call. It covers mass and volume within a tolerance,
  overall size, feature count and solid-body count; for assemblies also
  component count, mate count and no interference. Each check reports
  expected, actual and pass/fail. A value that cannot be measured reports
  `null`, never a pass. With no expectations it reports what it measured.
- **`measured_change`** on `create_extrusion`, `create_revolve` and
  `create_cut_extrude`: volume, overall size and body count before and after
  the feature. A feature that succeeds without changing the volume gets a
  `warning`.
- New adapter read `get_model_geometry_summary`: bounding box from each
  body's exact extreme points, solid-body count, volume, component and mate
  counts. It never rebuilds the model or clears the selection.

Packaging (#172):

- **PyPI and MCP Registry release.** Pushing a `v*` tag builds the package,
  publishes it to PyPI, creates the GitHub Release from this changelog and
  publishes `server.json` to the official MCP Registry. Both registries use
  the workflow's GitHub identity; no tokens are stored.
- **`uvx solidworks-mcp-python`** runs the server without cloning the repo
  (new `solidworks-mcp-python` entry point alongside `solidworks-mcp`).
- The server now reports the package version to MCP clients instead of
  FastMCP's default.

Engineering-data tools, contributed by @SaiqKamran (#117) and signed off live
against SolidWorks 2026:

- **`list_model_dimensions`** (#131): every dimension's editable full name
  (`D1@Sketch1`), value and system value, optionally for one feature.
- **`measure_entities`** (#132): area, perimeter, length, radius, distance
  and angle of one or two faces, edges or vertices.
- **`get_material`** (#133) and **`set_material`** (#134): read and assign a
  part's library material; the assignment is read back, and an unknown name
  is `not_found`.
- **`list_available_materials`** (#135): search the configured and built-in
  `.sldmat` libraries.
- **`get_custom_properties`** (#136) and **`set_custom_property`** (#137):
  read and write title-block/BOM properties, with resolved `$PRP:` values.
- **`export_flat_pattern`** (#138): a sheet-metal part's flat pattern to DXF
  or DWG.

Drawing-dimension tools, also contributed by @SaiqKamran (#117) and signed
off live against SolidWorks 2026:

- **`insert_model_dimensions`** (#144): the model's dimensions on the active
  drawing's views, each shown once; pictorial views are skipped unless named.
- **`arrange_dimensions`** (#145): moves dimensions outside the views in rows
  and checks the real geometry for overlaps; any that remain are listed in
  the error.

Drawing-package tools, the last part of @SaiqKamran's #117:

- **`insert_bom_table`** (#148): a bill of materials for an assembly drawing
  view (top-level, parts-only or indented), snapped to the sheet's BOM anchor
  with the library `bom-standard` template by default.
- **`set_sheet_scale`** (#149): sets the active sheet's scale and reads it back
  from the sheet.
- **`generate_drawing_package`** (#150): a complete A3 drawing of a part or
  assembly in one call: ISO sheet format, third-angle views plus an isometric
  at the largest standard scale that fits, model dimensions shown once and laid
  out with `arrange_dimensions`, a filled title block, view captions and a
  NOTES block, checked for overlaps on the read-back geometry, saved as
  `<drawing number>.SLDDRW` plus a PDF.

### Changed

- **The README installs with `uvx`.** Install uv, then run
  `uvx solidworks-mcp-python setup`. Every client config in the README runs
  `uvx solidworks-mcp-python`, with no local paths. Installing from a clone
  with `install.ps1` is on the docs Installation page. Use
  `solidworks-mcp-python`, not `solidworks-mcp`: `uvx solidworks-mcp`
  installs a different project.
- **The SolidWorks badge says "tested on 2026".** Other versions may work
  but haven't been tested, and the README now says so.

### Fixed

- **`solidworks-mcp setup` run through `uvx`** writes an entry that runs
  `uvx solidworks-mcp-python`, by uvx's full path, instead of a launcher in
  uv's cache folder, which stops working when uv cleans its cache. The
  start-up check still runs the launcher that is running setup.
- **`--help`** lists one line per option, instead of a garbled docstring.
- **Docs deploys are no longer skipped.** Pull-request docs builds have their
  own concurrency group, so they can't cancel a queued `main` deploy (#194).
- **`create_cut_extrude`**: a blind cut from a sketch inside the body (for
  example a circle on the Front Plane of a mid-plane block) returned no
  feature on SolidWorks 2025 and 2026. One-way cuts are now single-ended; when
  the requested direction finds no material (a sketch on a face, or on a plane
  at the edge of the body) the cut is retried the other way and the reply says
  so with `direction_flipped`. A cut that builds nothing either way fails with
  the new `feature_not_built` error type, which names what was tried (#193,
  COM pitfall #35).

Found in the live sign-off of the drawing-package tools on SolidWorks 2026:

- **`generate_drawing_package`** builds the sheet in separate COM steps
  (sheet, views, layout, dimensions, notes, check, title block), each followed
  by the settle pause; one long burst of drawing calls is the pattern that
  crashed SolidWorks 2026 (COM pitfall #26).
- **`generate_drawing_package`**: the DWG NO. and TITLE are shrunk to fit
  their title-block boxes, so a long drawing number no longer runs into the
  size box. A field that still does not fit is reported as an overlap. The new
  `title_block_text_height_mm` option sets a smaller text height.
- **`insert_bom_table`**: the table grows up from its bottom-left corner, so
  on a sheet with no format it no longer hangs below the sheet. The result
  includes the table's box, and a table that runs off the sheet is an error.

## [1.4.0] - 2026-10-22

Minor release. New tools and a uniform error contract; every change is
additive for MCP clients. Every new tool and fix was signed off live against
SolidWorks 2026.

### Added

- **`select_feature`** (#106): select a feature, sketch or plane by name
  (bare or `Name@Part`, optional append).
- **`select_face_edges`** (#119): find a face by side, point or reference
  plane and select its edges, optionally only circular or linear ones.
  Chains into `add_chamfer(edge_names=[])`.
- **`rebuild_model`** (#106): `ForceRebuild3` plus the feature errors
  SolidWorks reports, each with severity, error code, parent features and a
  hint.
- **`list_drawing_views`** (#106): the active drawing's view names.
- **Error contract** (#123): every tool runs inside one error boundary, and
  every error payload carries `error_type` and an actionable `hint` alongside
  `status`, `message` and `execution_time`. The categories are listed in the
  tool catalog.
- **Live demo runner** (#127): `tests/scripts/live_demo.ps1` runs one live
  test and prints its `[evidence]` lines.

### Fixed

- `exit_sketch` closes a sketch left open in SolidWorks even when the server
  lost track of it (#120).
- COM calls from the wrong thread are refused with a clear
  `com_wrong_thread` error instead of a cryptic `AttributeError` (#121).
- `create_drawing` falls back to a blank A-size drawing when no template is
  configured (#122).
- A short settle pause after every COM operation; back-to-back calls crashed
  SolidWorks 2026 in its idle-time refresh.

### Changed

- `save_assembly(include_references=True)` copies the assembly and its
  dependencies directly. Its tool-layer Pack-and-Go never worked on
  SolidWorks 2026 and was removed, along with the `native_pack_and_go_error`
  response field (#125).
- Depends on `pydantic-ai-slim[openai,anthropic,mcp]` instead of the full
  `pydantic-ai`; the server only uses those providers (#126).
- Docs build with `strict: true`; `mkdocs` is pinned below 2 (#46).
- Honest 100% coverage with no `# pragma: no cover`, and a test tree that
  mirrors `src/` (#124).

### Security

- `certifi` 2026.10.19 (drops compromised emSign roots), `pillow` 13.0.0,
  `virtualenv` 21.14.13; `aiohttp` is no longer a dependency (#126).

Tool count 134 → 138.

## [1.3.0] - 2026-10-13

Minor release.

### Added

- **`add_chamfer` tool** (#110): equal-distance chamfers on named or
  currently selected edges, wired through every adapter layer.
- **`get_selected_entities` tool** (#112): read which faces, edges and
  vertices are highlighted in the live SolidWorks UI, with their geometry.

### Fixed

- `create_cut_extrude` works again: the real `FeatureCut3` signature, and an
  explicit or tree-verified sketch instead of a guessed one (#109).
- The circuit breaker is per operation, so one failing tool no longer blocks
  the others (#109).
- `auto_center_marks` counts centre marks with the correct
  `swAnnotationType_e` value on R2026x (#107).
- `export_image` captures its own document's window, not whichever one is in
  front (#112).

### Security

- Pinned transitive `httpx2`/`httpcore2` and bumped `uv.lock` past the
  October 2026 Trivy CVEs; Dependabot added (#108, #111).

Tool count 132 → 134.

## [1.2.0] - 2026-09-06

Minor release — new tools, all additive and backward compatible. All three
verified live against SolidWorks 2026.

### Added

- **`create_reference_point` tool** (#58) — reference points on the active
  part: `along_curve` (a point on the edge under a coordinate, at a distance
  or percentage of its length) or `face_center`. Completes the reference-
  geometry set alongside `create_reference_plane` / `create_axis`.
- **`save_body_as_part` tool** (#62) — extract one named solid body from a
  multibody part to a standalone `.sldprt` via `CreateSaveBodyFeature`; the
  response lists every solid body found so an unknown name reports the real
  options.
- **`auto_center_marks` tool** (#63) — run SolidWorks' automatic centre-mark
  insertion (holes / fillets / slots) on a named drawing view, reporting the
  centre-mark count before and after.
- **Tutorial: "Smart Dimensions, Reference Points, Save Bodies & Centre
  Marks"** — a prompt-driven walkthrough of the three new tools plus
  `add_sketch_dimension`, captured from a live SolidWorks 2026 MCP session
  (real `export_image` screenshots), with the exact prompt text and the
  tool-call sequence each prompt produces.

Tool count 129 → 132. Also corrects a long-stale `drawing.py` tool count
(reported 8, 12 tools were actually registered → now the true 13).

## [1.1.0] - 2026-09-06

Minor release — new tools, all additive and backward compatible.

### Added

- **`rename_feature` tool** (#59) — rename a feature on the tree via the
  settable `IFeature.Name` property, with read-back verification and a
  name-collision guard. Wired through every adapter layer with mock + tool
  tests and `tests/test_live_sw_wave2.py`; verified live against SW 2026.
- **`set_units` tool** (#60) — set the document linear unit system
  (`mm`/`cm`/`m`/`in`/`ft`, plus aliases). Sets `swUnitSystem` and reads it
  back from the document to confirm adoption; the swconst integers were
  transcribed from a live `swconst.tlb` (the published API help omits them).
  `create_part`'s previously-ignored `units` parameter now routes through
  the same helper.
- **`list_open_documents` / `activate_document` tools** (#61) —
  `list_open_documents` is a read-only `ISldWorks.GetDocuments` enumeration
  (`title`, `path`, `type`, `is_active`); `activate_document` resolves a
  target by title / path / file name, calls `ActivateDoc3`, and verifies
  against `ActiveDoc`.
- **Granular API-lookup tools** (#64) — `lookup_api_method`,
  `lookup_api_interface`, `find_related_api_members` in the docs-discovery
  layer (`lookup_api_enum` split to a follow-up).
- **SoC `script_line` capture** (#28) — every `ToolCallRecord` now stores the
  rendered SolidWorks-as-Code line at write time; a startup `ALTER TABLE`
  check backfills the column on existing local databases.
- **Config toggles** — `SOLIDWORKS_MCP_SOC_LOGGING_ENABLED` (off by default)
  and `SOLIDWORKS_MCP_DOCS_INDEX_AUTO_REFRESH` (on, 21-day staleness).

### Fixed

- Tools that read `adapter.currentModel` now resync from `ISldWorks.ActiveDoc`
  first (shared `_sync_current_model_from_active`, factored out of the #91
  fix), so `set_units` / `rename_feature` / `get_model_info` work for
  documents opened in the SolidWorks UI rather than through a tool.

## [3.1.0] - 2026-03-11

### Fixed
- **Critical: SelectByID2 Type Mismatch** (Issue #8) - Replace `null` with `undefined` for COM optional parameters across all `SelectByID2` and `SaveAs` calls. COM interprets `null` as VT_NULL which causes DispInvoke type mismatch errors.
- **Sketch Selection Strategy** - Prioritize feature tree traversal (`FeatureByPositionReverse` + `GetTypeName2`) over `SelectByID2` for sketch selection. This approach is more reliable and avoids COM selection issues entirely.
- **Mass Properties Null Safety** - Add null coalescing guards in analysis tools to prevent `TypeError` when calling `.toFixed()` on sketch-only documents that return null for numeric properties.

### Removed
- Dead refactored modules (`index.refactored.ts`, `modeling-refactored.ts`, `api-refactored.ts`, `tsconfig.refactored.json`) that were never integrated
- Incomplete clean architecture directories (`src/application/`, `src/commands/`, `src/infrastructure/`) that added complexity without being wired into the server
- Duplicate `.eslintrc.json` (project uses `eslint.config.js` flat config)
- Unused package.json scripts (`build:refactored`, `dev:refactored`, `start:refactored`, `migrate`)

### Added
- `CLAUDE.md` project guide for AI contributors

### Changed
- Moved 7 analysis/architecture docs from repo root to `docs/` directory
- Updated package.json description and keywords to reflect actual architecture

## [3.0.9] - 2025-09-10

### Fixed
- **Critical: Winax Module Loading** - Reverted to simple ES module import pattern that matches working version
- **COM Object Access** - Fixed GetTitle/GetType/GetPathName property access on Document objects
- **Part Creation** - Use NewPart() method instead of NewDocument() with template

### Changed  
- **Installation Method** - Documented that local installation is required due to winax native module compilation
- **README Documentation** - Added clear warnings and explanations about winax installation requirements

### Technical
- Removed complex eval-based winax loading in favor of direct import
- Cleaned up test files and debugging artifacts
- Updated documentation to reflect installation limitations

### Known Issues
- Global npm installation does not work due to winax native module requirements
- Each Windows system must compile winax locally during npm install

## [3.0.8] - 2025-09-10

### Fixed
- **COM Object Method Access** - GetTitle/GetType are properties on Document objects, not Application
- **Part Creation** - Added fallback to NewDocument when NewPart fails

## [3.0.1 to 3.0.7] - 2025-09-10

### Fixed
- Multiple attempts to fix winax module loading and COM object creation
- Winston logger file-only output to prevent MCP protocol corruption
- Zod schema to JSON schema conversion for Claude Desktop tool visibility

## [2.2.0] - 2025-08-19

### Fixed
- **Critical: Handlebars Helper Registration** - Added all necessary Handlebars helpers (eq, ne, lt, gt, lte, gte, and, or, not) to fix VBA generation tools
- **Template Name Mismatch** - Fixed batch_export template mapping and created proper batch_export.vba template
- **Rebuild Model API** - Updated to use correct SolidWorks API methods (ForceRebuild3, EditRebuild, Rebuild) with fallback strategies
- **Close Model Error Handling** - Added safe error handling for title retrieval preventing COM object access errors
- **Export File Robustness** - Enhanced export functionality with format-specific handling and retry logic
- **Mass Properties Extraction** - Improved getMassProperties with comprehensive error handling

### Added
- batch_export.vba template for batch export operations
- Debug scripts (debug-server.mjs, debug-wrapper.mjs, test-fixes.mjs) for troubleshooting
- SWChecklist.md comprehensive testing checklist
- zod-to-json-schema dependency for schema validation
- ensureCurrentModel helper method in api.ts

### Improved
- Enhanced error handling across all API methods with multiple fallback strategies
- Better COM object access patterns for Windows SolidWorks compatibility
- Template compilation with proper error recovery
- API compatibility for different SolidWorks versions

## [2.1.0] - 2025-01-11

### Added
- **Massive VBA Generation Expansion** - Added 5 new comprehensive VBA generation modules
- **Part Modeling VBA Tools** - Reference geometry, advanced features (sweep, loft, boundary), patterns, sheet metal, surface modeling
- **Assembly Automation VBA** - Complete mate types, component management, interference analysis, configuration management
- **Drawing Automation VBA** - View creation, dimensioning, annotations, tables, sheet format management
- **File Management & PDM VBA** - Batch operations, custom properties, PDM vault operations, design tables
- **Advanced Features VBA** - Configurations, equations, simulation setup, API automation, error handling

### Improved
- Fixed TypeScript compilation errors for better CI/CD stability
- Added proper type definitions for dotenv
- Corrected template string interpolation in VBA code generation
- Enhanced error handling in VBA generation

### Technical
- Added 3,300+ lines of sophisticated VBA generation code
- Modular architecture with domain-specific modules
- Full TypeScript support with Zod validation
- Comprehensive error handling and logging capabilities

## [2.0.1] - 2025-01-11

### Fixed
- Repository URLs corrected to GitHub repo
- Package-lock.json added for CI/CD
- ESLint errors resolved

## [2.0.0] - 2025-01-11

### Added
- Complete architecture rewrite with enterprise features
- Macro recording and playback system
- SQL integration for design tables
- PDM vault management
- Knowledge base with ChromaDB integration
- State management system
- Cache management
- Advanced resource registry

## [1.0.0] - 2025-01-08

### Added
- Initial release of SolidWorks MCP Server
- Full SolidWorks API integration via COM
- VBA script generation from templates
- Support for modeling operations (create, modify, dimension control)
- Drawing automation tools
- Multi-format export capabilities (STEP, IGES, STL, PDF, DXF, DWG)
- Analysis tools (mass properties, interference, geometry checks)
- Batch processing capabilities
- Automatic Claude Desktop configuration
- Comprehensive TypeScript implementation
- Windows-native COM integration via winax

### Features
- 25+ MCP tools for SolidWorks automation
- Handlebars-based VBA template system
- Support for SolidWorks 2021-2025
- One-command npm installation
- Auto-configuration of Claude Desktop
- Type-safe TypeScript architecture

### Documentation
- Comprehensive README with examples
- Installation guide
- Contributing guidelines
- VBA template examples