# Spec Delta

## ADDED Requirements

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
