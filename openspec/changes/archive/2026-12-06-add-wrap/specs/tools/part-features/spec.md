## ADDED Requirements

### Requirement: A sketch is wrapped onto a face
The server SHALL register `add_wrap` (`face` a face_id or [x, y, z] mm
point, `kind` emboss, deboss or scribe, `thickness_mm`, `reverse`,
`sketch`). It SHALL wrap the sketch's closed contours onto the face. An
emboss SHALL add volume and a deboss remove it, with the change in the
reply; a scribe SHALL add a face, with the face counts in the reply. A wrap
that builds nothing, changes nothing, or changes the volume the wrong way
SHALL be an error with no wrap left. A bad kind or thickness, an unknown
sketch or face, and a document that is not a part SHALL be errors. Every
adapter layer SHALL expose it.

#### Scenario: A square on a cylinder
- **WHEN** 10 x 10 mm squares are wrapped 2 mm onto a cylinder of radius
  20 mm
- **THEN** the emboss adds 210 mm^3, the deboss removes 190 mm^3, the scribe
  adds one face, and a square that misses the cylinder is refused
