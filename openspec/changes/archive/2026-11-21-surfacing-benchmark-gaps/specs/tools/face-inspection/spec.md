# Spec Delta

## ADDED Requirements

### Requirement: list_faces reads surface bodies

`list_faces` SHALL describe the faces of surface bodies as well as solid
bodies, solid bodies first, with `body_index` counting across both. Each
face SHALL carry `body` (the body's name) and `body_kind` (`solid` or
`surface`). A part with no body of either kind SHALL be reported as an
error.

#### Scenario: A part with only a surface

- **WHEN** the part holds one planar surface of 100 x 50 mm and no solid
- **THEN** `list_faces` returns one face with `body_kind: "surface"` and
  `area_mm2` 5000
