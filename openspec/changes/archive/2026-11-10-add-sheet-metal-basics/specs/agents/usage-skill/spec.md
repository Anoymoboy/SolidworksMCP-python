# Spec Delta

## ADDED Requirements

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
