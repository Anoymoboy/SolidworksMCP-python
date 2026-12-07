# tools/model-view Specification

## Purpose
Lets an agent turn, zoom and draw the active part or assembly on screen and
read the view back.

## Requirements
### Requirement: The on-screen view is set and read back
The server SHALL register `set_view` (optional `orientation` one of front,
back, left, right, top, bottom, isometric, dimetric, trimetric; `zoom_to_fit`,
default true; optional `display_mode` one of wireframe,
hidden_lines_removed, hidden_lines_visible, shaded, shaded_with_edges) and
`get_view`. Both SHALL reply with `orientation` (a standard view's name or
"custom"), `toward_viewer` (a unit vector), `scale` and `display_mode`, read
from SOLIDWORKS. A view that does not read back as asked SHALL be an error;
a bad orientation or display mode, and a drawing, SHALL be refused with the
view unchanged.

#### Scenario: Top, shaded with edges
- **WHEN** `set_view` turns a block to top with shaded_with_edges
- **THEN** `orientation` is top, `toward_viewer` is (0, 1, 0), the display
  mode reads back, and a second zoom to fit gives the same scale

### Requirement: Every adapter layer exposes the view tools
The base adapter interface, circuit breaker, connection pool, mock adapter
and real adapter SHALL each expose `set_view` and `get_view`, the mock with
the same names and errors.

#### Scenario: Mock view
- **WHEN** the mock sets the right view in wireframe
- **THEN** `get_view` reads right, (1, 0, 0) and wireframe
