# tools/model-section Specification

## Purpose
Lets an agent show the inside of a model in a picture.

## Requirements
### Requirement: The view can be cut with a plane
The server SHALL register `set_model_section` (`plane`, optional
`offset_mm` and `reverse`) and `clear_model_section` for the active part or
assembly. `set_model_section` SHALL cut the view, replacing a section
already shown, and reply with the section read back and the one it
replaced; the model SHALL NOT change. `clear_model_section` SHALL take the
cut off and reply with it (null when none was shown). A blank or unknown
plane, an offset that is not a number, and a drawing SHALL be errors.

#### Scenario: A block cut twice
- **WHEN** a 40 x 30 x 20 mm block is cut on Right Plane at 20 mm and then on
  Front Plane at 5 mm with the other side kept
- **THEN** each section reads back, the second names the first as replaced,
  clearing removes the Front Plane section, and the volume stays 24 000 mm3

### Requirement: Every adapter layer exposes the section cut
The base adapter interface, circuit breaker, connection pool, mock adapter
and real adapter SHALL each expose `set_model_section` and
`clear_model_section`.

#### Scenario: Mock section
- **WHEN** the mock shows two sections and clears
- **THEN** the second replaces the first and clearing returns it
