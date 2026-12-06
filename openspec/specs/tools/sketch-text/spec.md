# tools/sketch-text Specification

## Purpose
Lets an agent letter a part: text placed in a sketch with its size and
font, read back, ready to extrude as raised or engraved lettering.

## Requirements
### Requirement: Text is added to the open sketch
The server SHALL register `add_sketch_text` (`text`, `x`, `y`, and
optional `height`, `font`, `bold`, `italic`). It SHALL place the text in
the open sketch at the sketch point and reply with the text read back:
string, position, height, font, bold, italic and edge count. Empty text,
a bad height or no open sketch SHALL be errors with nothing added.

#### Scenario: Engraved lettering
- **WHEN** "MCP" 8 mm high is placed in a sketch on a plate's face and the
  sketch is cut 1 mm
- **THEN** the reply reads "MCP" at 8 mm and the plate's volume drops

### Requirement: Every adapter layer exposes add_sketch_text
The base adapter interface, circuit breaker, connection pool, mock adapter
and real adapter SHALL each expose `add_sketch_text`, the mock with the
same names and errors.

#### Scenario: Mock text
- **WHEN** the mock adds "AB" 5 mm high at (10, 20)
- **THEN** it reads back "AB", 5 mm, at (10, 20)
