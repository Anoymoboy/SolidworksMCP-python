# tools/appearance Specification

## Purpose
Lets an agent colour a part, one body or one face, read back.

## Requirements
### Requirement: Colours are set and removed
The server SHALL register `set_appearance` (`color`, optional `scope` part,
body or face, `point_mm` for a body or face, `transparency`). It SHALL set
the colour and reply with it read back; "none" SHALL remove a body's or
face's own colour. A bad colour, scope or point, a point on no face, a
removal on the part and a document that is not a part SHALL be errors.

#### Scenario: Two blocks
- **WHEN** a part is coloured red, its second block blue at 30 %
  transparency and a face of the first block green
- **THEN** each reads back, they are unchanged after a rebuild, and
  removing the face's colour leaves it with none of its own

### Requirement: Every adapter layer exposes set_appearance
The base adapter interface, circuit breaker, connection pool, mock adapter
and real adapter SHALL each expose `set_appearance`, the mock with the same
names and errors.

#### Scenario: Mock colour
- **WHEN** the mock colours a part "#FF0000"
- **THEN** it reads back #FF0000
