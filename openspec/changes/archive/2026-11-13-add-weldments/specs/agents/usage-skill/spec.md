# Spec Delta

## ADDED Requirements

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
