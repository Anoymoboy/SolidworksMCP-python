# tools/model-notes Specification

## Purpose
Lets an agent put notes on a part's or assembly's 3D model, list them and
remove them.

## Requirements
### Requirement: Model notes are added, listed and deleted
The server SHALL register `add_model_note` (`text`, `position_mm`,
optional `face_point_mm`), `list_model_annotations` and
`delete_model_annotation` (`name`). A note SHALL be read back with its
position and, with a face point, attached to that face with a leader. Empty
text, a bad point, a point on no face, an unknown name and a document that
is not a part or assembly SHALL be errors.

#### Scenario: A plate's notes
- **WHEN** a plate gets a note with a leader to its top face and a free
  note, and the free one is deleted
- **THEN** the first reads back attached to a face, both are listed, and
  one is left after the delete

### Requirement: Every adapter layer exposes the model note methods
The base adapter interface, circuit breaker, connection pool, mock adapter
and real adapter SHALL each expose `add_model_note`,
`list_model_annotations` and `delete_model_annotation`, the mock with the
same names and errors.

#### Scenario: Mock notes
- **WHEN** the mock adds two notes and deletes one
- **THEN** one is left
