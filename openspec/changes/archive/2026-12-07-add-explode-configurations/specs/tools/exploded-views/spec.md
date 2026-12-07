## ADDED Requirements

### Requirement: An assembly holds several exploded views, per configuration
The server SHALL register `add_exploded_view`. It SHALL add a new, empty
exploded view to the active configuration of the active assembly and show
it; later explode steps go into it. `set_exploded` SHALL take an optional
`view` (a name `list_explode_steps` reports) and show or collapse that view,
activating its configuration first when it belongs to another. Every
explode reply SHALL carry `configuration` (the active one), `view` (the
current view, or None when it cannot be told), `views` (this
configuration's) and `views_by_configuration`. An unknown view SHALL be an
error naming the views, with nothing changed.

#### Scenario: Two views in one configuration
- **WHEN** a block is exploded 30 mm along x, `add_exploded_view` adds a
  second view, and the block is exploded 20 mm along y in it
- **THEN** `views` lists both; showing the first puts the block 30 mm along
  x from its place and the second 20 mm along y

#### Scenario: A view of another configuration
- **WHEN** a second configuration has its own view (40 mm along z) and
  `set_exploded` shows the first configuration's view
- **THEN** the first configuration is active and the block is 30 mm along x
