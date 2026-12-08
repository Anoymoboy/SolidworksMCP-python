# tools/material-properties Specification

## Purpose
The physical properties of the material assigned to a part, read from its library.

## Requirements

### Requirement: The assigned material's physical properties are read from its library
`get_material_properties` (optional `configuration`) SHALL return the active
part's `material`, `database`, `classification`, the library `file`,
`properties` (density kg/m^3; elastic and shear modulus, yield and tensile
strength MPa; Poisson's ratio; thermal conductivity W/(m K); specific heat
J/(kg K); thermal expansion 1/K) as the library gives them, `missing` (the
fields the library leaves out) and `density_read_kg_m3` (mass / volume).
A part with no material, a material no configured library holds, and any
document but a part SHALL be refused.

#### Scenario: AISI 1020 on a block
- **WHEN** a 40 x 30 x 20 mm block carries AISI 1020
- **THEN** the properties give density 7900 kg/m^3, elastic modulus
  200000 MPa and yield strength 351.571 MPa, and `density_read_kg_m3` is
  7900

#### Scenario: No material
- **WHEN** the part has no material
- **THEN** the call is refused as not found, naming `set_material`

### Requirement: Every adapter layer exposes get_material_properties
The base adapter interface, circuit breaker, connection pool, mock adapter
and real adapter SHALL each expose `get_material_properties`, the mock
with the same fields and errors.
