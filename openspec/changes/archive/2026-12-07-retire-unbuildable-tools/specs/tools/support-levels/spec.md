## ADDED Requirements

### Requirement: Unbuildable tools are retired

A tool that SolidWorks cannot back through its API SHALL be removed from the
server rather than kept registered as a `planned` placeholder.

#### Scenario: A planned tool with no API route
- **WHEN** triage finds a planned tool has no SolidWorks API route
- **THEN** the tool, its schema, its support-level and hint entries, its tests
  and its catalog entry are removed in one change

#### Scenario: A retired name is called
- **WHEN** a client calls a retired tool name
- **THEN** the server reports an unknown tool, and no tool says it is planned
  for that work
