# tools/remove-material Specification

## Purpose
Lets an agent take a material off a part.

## Requirements
### Requirement: A part's material can be removed
The server SHALL register `remove_material` (optional `configuration`, all
when omitted) for the active part. It SHALL take the material off, read it
back and reply with the material it had (`removed`, null when none); a
material still reported afterwards and a document that is not a part SHALL
be errors.

#### Scenario: A steel block
- **WHEN** the material is removed from a 24 000 mm3 Plain Carbon Steel block
- **THEN** `removed` is Plain Carbon Steel, the part reports no material and
  weighs 24 g, and a second call reports there was none

### Requirement: Every adapter layer exposes remove_material
The base adapter interface, circuit breaker, connection pool, mock adapter
and real adapter SHALL each expose `remove_material`.

#### Scenario: Mock removal
- **WHEN** the mock removes a material it was given
- **THEN** it names that material, and none the second time
