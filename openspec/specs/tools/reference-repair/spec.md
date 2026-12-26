# tools/reference-repair Specification

## Purpose
Lets an agent find broken file references in an assembly or drawing and
point them at the right files.

## Requirements
### Requirement: References are listed and replaced
The server SHALL register `list_references` (`document_path`, optional
`all_levels`) and `replace_reference` (`document_path`, `old_reference`,
`new_reference`). `list_references` SHALL list each referenced file and
whether it is missing on disk. A path on another server than the document's
SHALL be listed with `network_path` true and `missing` null, without looking
it up, and a read SOLIDWORKS fails SHALL be an error, not an empty list.
`replace_reference` SHALL repoint the
reference in the closed document and reply with the references read back.
A relative path, a wrong file type, a missing document or new file, mixed
types, a path not referenced and an open document SHALL be errors.

#### Scenario: A moved part
- **WHEN** an assembly's part file is renamed
- **THEN** `list_references` lists it as missing, `replace_reference`
  points the assembly at another part, and the assembly opens with that
  part

### Requirement: Every adapter layer exposes the reference methods
The base adapter interface, circuit breaker, connection pool, mock adapter
and real adapter SHALL each expose `list_references` and
`replace_reference`, the mock with the same names and errors.

#### Scenario: Mock references
- **WHEN** the mock replaces a seeded reference
- **THEN** it lists the new path
