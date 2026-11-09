# Spec Delta

## MODIFIED Requirements

### Requirement: The skill teaches cross-tool use of the server

The package SHALL include a skill named `solidworks-mcp`: a `SKILL.md` with
a name and a description in its frontmatter, plus reference files. It SHALL
cover:

- the build order: create or open a document, `create_sketch`, draw,
  `exit_sketch`, then the feature tool; and `verify_model` as the last step;
- units: inputs in millimetres and degrees, naming each input that takes
  metres instead;
- choosing planes, faces and edges, and preferring a whole face over a point
  on an edge;
- identifying a face from a description by its geometry with `list_faces`
  (surface type, size, convexity, groups) before acting on it, and passing
  its `point_on_face_mm` to the tool that acts on it;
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
