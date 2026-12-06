# tools/surface-finish Specification

## Purpose
Lets an agent put surface finish symbols on a drawing: the roughness a
surface needs, whether it is machined, and how, attached to an edge and
read back.

## Requirements
### Requirement: Surface finish symbols are added to edges
The server SHALL register `add_surface_finish` (`view`, `edge_point_mm`,
`roughness`, and optional `roughness_min`, `machining`, `method`,
`allowance`, `sampling_length`). It SHALL attach the symbol to the edge of
the view nearest the model point and reply with the symbol read back. A
point on no edge, an unknown view, a bad roughness or machining value SHALL
be errors with nothing added.

#### Scenario: A milled top face
- **WHEN** a plate's top edge in a front view gets a machining-required
  symbol, Ra 3.2, method "Milled"
- **THEN** the reply reads machining required, roughness 3.2, method
  Milled, attached to the edge, and the view has one surface finish symbol

### Requirement: Every adapter layer exposes add_surface_finish
The base adapter interface, circuit breaker, connection pool, mock adapter
and real adapter SHALL each expose `add_surface_finish`, the mock with the
same names and errors.

#### Scenario: Mock symbol
- **WHEN** the mock adds a symbol with roughness 1.6
- **THEN** it reads back roughness 1.6 in that view
