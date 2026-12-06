# agents/usage-skill Specification

## Purpose
TBD - created by archiving change agent-skill-and-instructions. Update Purpose after archive.
## Requirements
### Requirement: The skill teaches cross-tool use of the server

The package SHALL include a skill named `solidworks-mcp`: a `SKILL.md` with
a name and a description in its frontmatter, plus reference files. It SHALL
cover:

- starting from a supplier's STEP, IGES or Parasolid file with
  `import_model` (optionally saved as a SOLIDWORKS file), read back;
- the build order: create or open a document, `create_sketch`, draw,
  `exit_sketch`, then the feature tool; and `verify_model` as the last step;
- editing the open sketch: `sketch_trim`, `sketch_extend`,
  `sketch_convert_entities`, `sketch_fillet`, `sketch_chamfer` and
  `sketch_split`, each reading the sketch back;
- cutting by revolving, sweeping or lofting sketches: `create_cut_revolve`,
  `create_cut_sweep` and `create_cut_loft`, each checked by the volume it
  removes;
- units: inputs in millimetres and degrees, naming each input that takes
  metres instead;
- choosing planes, faces and edges, and preferring a whole face over a point
  on an edge;
- the mates of an assembly: `list_mates` to see them, `edit_mate` to change
  a distance, an angle or the alignment, `delete_mate` to remove one, each
  read back;
- exploding an assembly: `add_explode_step` along an assembly axis,
  `list_explode_steps`, `delete_explode_step` and `set_exploded`, each read
  back from the components' positions;
- identifying a face from a description by its geometry with `list_faces`
  (surface type, size, convexity, groups) before acting on it, and passing
  its `point_on_face_mm` to the tool that acts on it;
- variants and driven sizes: `add_configuration`,
  `activate_configuration`, `delete_configuration`, `set_dimension` with
  `configurations` (this, all or names) and `get_dimension` with
  `configuration`; global variables and equations with `list_equations`,
  `add_equation`, `edit_equation` and `delete_equation`, each value read
  back after the rebuild; a family of configurations from a design table
  with `create_design_table`, `read_design_table`, `edit_design_table`
  and `delete_design_table` (Excel required), each value read back;
- the part features: `add_shell` (walls and removed faces), `add_draft`
  (neutral face and angle), `add_rib` (an open sketch), `pattern_linear`
  (rows and grids), `add_hole` (standard holes by size, tapped holes with
  cosmetic threads), `add_cosmetic_thread`, `combine_bodies` and
  `split_body`, each checked through its `measured_change` against a hand
  volume or body count;
- the simulation workflow: identify the fixture and load faces with
  `list_faces`, `create_study`, `set_study_material`, `add_fixture`,
  `add_load` (N, MPa), `mesh_study`, check the setup with `list_studies`,
  `run_study`, then `get_study_results`, comparing the result with a hand
  estimate before reporting it;
- the frame workflow: solid blocks (`merge_result: false`) where the frame
  is supported or takes a point load, `create_study`, `set_study_beams`
  (trusses for cables and rods whose ends meet other members; a truss end
  does not connect to a block), `add_fixture` and point `add_load` on the
  blocks' faces, `add_load` on `beams` (N, or N/m with `per_length`),
  `add_gravity` when the problem includes it, then `run_study` and the beam
  stresses from `get_study_results`, checked against a beam-theory
  estimate;
- the frequency and buckling workflows: `create_study` with `study_type`
  `frequency` or `buckling` and `modes`, material and fixtures as for a
  static study, a load on a frequency study only to pre-stress it (it
  shifts the frequencies), a load on a buckling study,
  then `run_study` and the modes from `get_study_results`; the buckling load
  is the applied loads times `critical_load_factor`; both checked against a
  hand estimate (a cantilever's first frequency, a column's Euler load);
- the assembly workflow: `create_study` on the assembly, faces named by
  `component` and a point in that part's coordinates (`list_faces` with
  `component`), `set_study_material` per component, `add_contact_set` for
  parts that touch without being bonded (touching parts are bonded
  otherwise), `add_bolt_connector` (after a no-penetration contact set
  between the bolted parts) and `add_pin_connector` for fasteners,
  then `connector_forces` from `get_study_results`, checked against
  equilibrium;
- the setup controls: a `symmetry` fixture on a half or quarter model's
  cut faces, a `torque` load (N·m) on a shaft's cylindrical faces,
  a force on the bearing half of a hole for a pin pressing on it,
  `add_mesh_control` for a finer mesh where stress concentrates,
  `list_study_setup` and `remove_study_item` to change a setup instead of
  starting a new study, and `probe_study_results` for values at a given
  place (or `component_stress` per component), each checked against a hand
  estimate;
- the drawing workflow: `create_drawing` and `create_drawing_view`, then
  `create_section_view`, `create_detail_view`, `create_projected_view` and
  `create_auxiliary_view` from model points; `add_balloons` on an assembly
  view; `insert_model_dimensions`, then `add_dimension` and
  `add_hole_callout` for what the model's dimensions miss;
  `update_sheet_format` and `update_title_block`; more sheets with
  `add_sheet`, `activate_sheet`, `list_sheets` and `delete_sheet`;
  revisions with `add_revision` and `list_revisions`; then
  `validate_drawing_completeness`, fixing each finding with the tool it
  names, and the analyses to read every value back;
- reading back after every change, and what a success does and does not
  prove;
- recovering from a failure (`rebuild_model`, `undo`, `get_model_info`);
- the tools that can't run yet and the known faults agents must work around;
- when to use the VBA generation tools instead.

`SKILL.md` SHALL stay under 500 lines and put detail in the reference files.

#### Scenario: An agent reads the skill

- **WHEN** an agent loads `SKILL.md`
- **THEN** its frontmatter has `name: solidworks-mcp` and a description that
  says when to use it
- **AND** its body lists the build order and the unit rule

#### Scenario: An agent must find a described face

- **WHEN** an agent is asked to act on "the two bolt holes" of an open part
- **THEN** the skill tells it to call `list_faces`, pick the faces by
  surface type, size and convexity, and use their reported points

#### Scenario: An agent is asked for a stress result

- **WHEN** an agent is asked for the maximum displacement of a part under a
  described load
- **THEN** the skill leads it through the simulation workflow and tells it to
  sanity-check the number against a hand estimate before reporting it

#### Scenario: An agent is asked to analyse a frame

- **WHEN** an agent is asked for the deflection of a weldment frame with a
  cable, a distributed load and gravity
- **THEN** the skill leads it through the frame workflow: the members as
  beams, the cable a truss only where both its ends meet other members
  (otherwise a slender beam), solid blocks for the supports and point
  loads, the distributed load per length on its beam, and gravity
- **AND** tells it to report beam stresses, not von Mises

#### Scenario: An agent is asked for a natural frequency or a buckling load

- **WHEN** an agent is asked for a bracket's first natural frequency, or the
  load at which a column buckles
- **THEN** the skill leads it through the frequency or buckling workflow,
  loading the frequency study only when the problem pre-stresses the part
- **AND** tells it to report the buckling load as the applied load times
  `critical_load_factor`, checked against a hand estimate

#### Scenario: An agent is asked about a bolted joint

- **WHEN** an agent is asked for the force in a bolt joining two plates
- **THEN** the skill leads it through the assembly workflow: component
  faces, a no-penetration contact between the plates, the bolt connector,
  and the bolt's axial force from `connector_forces`
- **AND** tells it to check that force against the applied load

#### Scenario: An agent is asked for the stress at a place

- **WHEN** an agent is asked for the stress at the middle of a shaft under a
  torque
- **THEN** the skill leads it to a `torque` load on the shaft's cylindrical
  faces and `probe_study_results` at that point
- **AND** tells it to check the value against 16 T / (pi d^3) before
  reporting it

#### Scenario: An agent is asked for a hollow part with holes

- **WHEN** an agent is asked for an open box with 2 mm walls and four M5
  tapped holes in a row on its rim
- **THEN** the skill leads it to `add_shell` with the top face removed,
  `add_hole` (`tapped`, `M5`) at the hole centres or one hole and
  `pattern_linear`
- **AND** tells it to check each step's `measured_change` against the
  volume it expects

#### Scenario: An agent is asked for a short and a long variant

- **WHEN** an agent is asked for a part in two lengths
- **THEN** the skill leads it to `add_configuration` for the second length
  and `set_dimension` with that configuration only
- **AND** tells it to check each configuration's value with `get_dimension`

#### Scenario: An agent is asked for a detail drawing

- **WHEN** an agent is asked for a drawing of a part with a section through
  its hole, the hole's diameter dimensioned and the title filled in
- **THEN** the skill leads it through the drawing workflow with model points
  for the section and the dimension
- **AND** tells it to finish with `validate_drawing_completeness` and fix
  every finding

### Requirement: The skill names only real tools, correctly

Every tool name the skill mentions SHALL be a tool the server registers. A
tool the skill tells agents to call SHALL NOT be one that can't run yet
(every call returns `not_supported`).

#### Scenario: A tool is renamed or removed

- **WHEN** a tool the skill names is no longer registered
- **THEN** the test suite fails, naming the tool and the skill file

#### Scenario: The skill recommends a tool that can't run

- **WHEN** the skill's build steps name a tool that returns `not_supported`
  for every call
- **THEN** the test suite fails

### Requirement: The server serves the skill

The server SHALL expose the skill as MCP resources: `SKILL.md` at
`skill://solidworks-mcp/SKILL.md`, a manifest listing its files, and each
reference file. Reading them SHALL need no SolidWorks connection.

#### Scenario: A client lists the server's resources

- **WHEN** a client lists resources on a running server, in mock mode or real
- **THEN** `skill://solidworks-mcp/SKILL.md` is listed
- **AND** reading it returns the same text as the packaged `SKILL.md`

### Requirement: One command installs the skill into an agent

`solidworks-mcp skill install` SHALL copy the packaged skill into
`<skills folder>/solidworks-mcp/`. The skills folder SHALL be Claude Code's
user folder (`~/.claude/skills`) by default, the current project's
`.claude/skills` with `--project`, or any folder given with `--dir`. It
SHALL report the path it wrote.

It SHALL write only inside `<skills folder>/solidworks-mcp/`, SHALL NOT read
or change any other file (no client config, no other skill), and SHALL work
offline with no account or token. When the folder already holds the skill,
it SHALL replace the packaged files and leave any other file in that folder
alone. `--dry-run` SHALL report what it would write without writing.

#### Scenario: First install for Claude Code

- **WHEN** a user runs `solidworks-mcp skill install`
- **THEN** `~/.claude/skills/solidworks-mcp/SKILL.md` exists, identical to
  the packaged one
- **AND** the command prints that path

#### Scenario: Upgrading after a new release

- **WHEN** the skill folder already holds an older copy and a file the user
  added
- **THEN** the packaged files are replaced
- **AND** the user's file is unchanged

#### Scenario: Another agent

- **WHEN** a user runs `solidworks-mcp skill install --dir <folder>`
- **THEN** the skill is written to `<folder>/solidworks-mcp/`

#### Scenario: The target can't be written

- **WHEN** the skills folder can't be created or written
- **THEN** the command exits with an error that names the path
- **AND** nothing outside that path has changed

### Requirement: The skill teaches building and checking sheet metal parts

The `solidworks-mcp` skill SHALL cover sheet metal: start with
`create_base_flange` from a sketch (never by extruding a solid), add
`add_edge_flange` and `add_hem` on edges identified by point in mm, read the
gauge back with `get_sheet_metal_parameters`, and check the blank with
`set_sheet_metal_flat` or `export_flat_pattern`. It SHALL name every sheet
metal tool that is still experimental.

#### Scenario: An agent is asked for a bent bracket

- **WHEN** an agent loads the skill to build a 2 mm L-bracket
- **THEN** it finds the order sketch → `create_base_flange` →
  `add_edge_flange` → `get_sheet_metal_parameters`, and every tool name in
  that section is a registered tool

### Requirement: The skill covers weldments

The usage skill SHALL have a weldments section covering:
- building a frame: `create_3d_sketch`, `add_3d_line`, `exit_sketch`,
  `list_weldment_profiles`, `add_structural_member`
- how to split segments into groups (each a chain without branches, or
  parallel segments)
- that later groups are trimmed against earlier ones
- how to check member lengths with the payload or
  `get_cut_list_properties`
- managing cut list folders with `manage_cut_list` and tabling them on a
  drawing with `insert_weldment_cut_list`

#### Scenario: The section exists

- **WHEN** `tests/integration/test_skill_content.py` runs
- **THEN** the skill mentions `add_structural_member` and
  `create_3d_sketch`

### Requirement: The skill covers benchmark-style weldment frames

The usage skill's weldments section SHALL cover:
- arcs in 3D sketches (`add_3d_arc`) and reading the sketch length
  (`get_sketch_lengths`);
- building a 3D sketch from views: computing points from projected angles
  instead of dimensioning angles in 3D (Hint 1);
- `butt1` / `butt2` corners and profile alignment;
- clean trims with `trim_members_to_plane`, many-member miters with
  `miter_corner` (Hint 2), one body's mass with
  `get_body_mass_properties`;
- the checks that area × centre-line length gives for miter, butt and arc
  members.

#### Scenario: The section names the new tools

- **WHEN** `tests/integration/test_skill_content.py` runs
- **THEN** the skill mentions `add_3d_arc`, `trim_members_to_plane` and
  `miter_corner`

### Requirement: The skill covers surfacing

The usage skill SHALL have a surfacing section covering:
- curves: `add_spline` in a 3D sketch, `create_curve_through_points`,
  projected and composite curves, `create_helix`
- building surfaces from sketches, and that sketches for surfaces may be
  open
- picking faces and edges by a point, found with `list_faces`
- knitting, trimming (standard and mutual, keep or remove), extending,
  filling and thickening
- checking a surface with `list_surface_bodies` (area, open edges)
  before thickening or knitting into a solid

#### Scenario: The section exists

- **WHEN** `tests/integration/test_skill_content.py` runs
- **THEN** the skill mentions `create_boundary_surface` and
  `knit_surfaces`
