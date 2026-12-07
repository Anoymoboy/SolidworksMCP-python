# tools/exploded-views Specification

## Purpose
Lets an agent explode an assembly along its axes for drawings and
instructions: add, list and delete explode steps, and explode or collapse
the view, each read back from the components' positions.

## Requirements
### Requirement: Explode steps are added, listed and deleted
The server SHALL register `add_explode_step` (`components`, `axis` one of
x, y, z, -x, -y, -z, `distance_mm`), `list_explode_steps`,
`delete_explode_step` (`name`) and `set_exploded` (`exploded`).
`add_explode_step` SHALL make the assembly's exploded view when there is
none, add the step, and reply with every step and how far each component
moved, read back. An unknown component or step, a bad axis or distance,
and a step that does not move its components SHALL be errors with the
assembly unchanged.

#### Scenario: A block pulled out
- **WHEN** a block of a two-block assembly is exploded 30 mm along x
- **THEN** the step is listed with 30 mm and the block's origin moved
  30 mm in x; collapsing puts it back and exploding moves it again

#### Scenario: A step deleted
- **WHEN** the step is deleted
- **THEN** no steps are listed and the block is back where it was

### Requirement: Every adapter layer exposes the explode tools
The base adapter interface, circuit breaker, connection pool, mock adapter
and real adapter SHALL each expose the four tools, the mock with the same
names and errors.

#### Scenario: Mock explode
- **WHEN** the mock adds a step for one component
- **THEN** it lists one step with that component and distance

### Requirement: An assembly explodes automatically
The server SHALL register `auto_explode`. It SHALL explode the active
assembly with SOLIDWORKS' automatic explode, show it exploded, and reply
with the steps, `moved_mm` for every component (read from its position)
and `moved` (those that moved). An assembly that already has explode steps
SHALL be refused, and a call that moves no component SHALL be an error.

#### Scenario: Two mated boxes
- **WHEN** two boxes mated 30 mm apart along z are exploded automatically
- **THEN** one moves 33.2 mm along z only, the other stays, and a second
  `auto_explode` is refused
