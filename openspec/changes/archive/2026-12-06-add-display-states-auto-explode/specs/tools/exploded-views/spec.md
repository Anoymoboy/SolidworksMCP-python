## ADDED Requirements

### Requirement: An assembly explodes automatically
The server SHALL register `auto_explode`. It SHALL explode the active
assembly with SOLIDWORKS' automatic explode, show it exploded, and reply
with the steps, `moved_mm` for every component (read from its position)
and `moved` (those that moved). An assembly that already has explode steps
SHALL be refused, and a call that moves no component SHALL be an error.

#### Scenario: Two mated boxes
- **WHEN** two boxes mated 30 mm apart along z are exploded automatically
- **THEN** one moves 33.2 mm along z only, the other stays, and a second
  `auto_explode` is refused
