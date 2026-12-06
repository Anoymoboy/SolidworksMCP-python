# tools/component-mass Specification

## Purpose
Lets an agent see how an assembly's mass is spread: each component's mass,
material and centre of mass.

## Requirements
### Requirement: Components are measured one by one
The server SHALL register `get_component_mass_properties` (optional
`components`, names as `list_components` gives them). It SHALL reply with
each component's mass, volume, density, material, centre of mass in
assembly coordinates and share of the assembly's mass, and the assembly's
total. A part document, an unknown component and an empty list SHALL be
errors.

#### Scenario: A block and a steel plate
- **WHEN** an assembly holds a 24 000 mm3 block with no material and a
  9 000 mm3 steel plate
- **THEN** the plate reads 70.2 g in Plain Carbon Steel, the block 24 g,
  and the assembly 94.2 g, whether all components or one is asked for

### Requirement: Every adapter layer exposes get_component_mass_properties
The base adapter interface, circuit breaker, connection pool, mock adapter
and real adapter SHALL each expose `get_component_mass_properties`, the
mock with the same names and errors.

#### Scenario: Mock components
- **WHEN** the mock measures two inserted components
- **THEN** each reads 24 g, half the assembly
