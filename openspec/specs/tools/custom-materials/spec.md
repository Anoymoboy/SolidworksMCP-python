# tools/custom-materials Specification

## Purpose
Custom materials written to a server-owned library, assigned and read back.

## Requirements

### Requirement: Custom materials are written, assigned and read back
The server SHALL register `create_material` (required `name`; `density_kg_m3`,
required unless `based_on` names a library material; optional
`elastic_modulus_mpa`, `poisson_ratio`, `shear_modulus_mpa`,
`yield_strength_mpa`, `tensile_strength_mpa`, `thermal_conductivity_w_mk`,
`specific_heat_j_kgk`, `thermal_expansion_per_k`; `classification`, default
"Custom"; `library`, default "MCP Materials"; `apply`, default true;
`replace`, default false) and `delete_material` (`name`, `library`). The
material SHALL be written to a library file in the first configured
material folder that is not the built-in one, and only to a library the
server wrote. With `apply` the material SHALL be assigned to the active
part and the reply SHALL carry the material read back and the density
measured from mass and volume. A name already in the library without
`replace`, a library the server did not write, no configured folder, an
unknown `based_on` and a missing density SHALL be refused with no file
changed.

#### Scenario: A 2000 kg/m^3 material on a block
- **WHEN** `create_material` writes "Test Alloy" at 2000 kg/m^3 and assigns
  it to a 40 x 30 x 20 mm block
- **THEN** the part reads "Test Alloy" from the library, the measured
  density is 2000 kg/m^3 and the mass 48 g

#### Scenario: The user's own library is left alone
- **WHEN** `create_material` names a library file the server did not write
- **THEN** it is refused and the file is unchanged

### Requirement: A failed-looking assignment that applied is a success
`set_material` and `remove_material` SHALL decide from the material read
back, not from an exception raised by `SetMaterialPropertyName2`.

#### Scenario: The call raises but the material applies
- **WHEN** `SetMaterialPropertyName2` raises and the part then reads the
  material asked for
- **THEN** `set_material` succeeds

### Requirement: Every adapter layer exposes the material library tools
The base adapter interface, circuit breaker, connection pool, mock adapter
and real adapter SHALL each expose `create_material` and `delete_material`,
the mock with the same names and errors, and its `set_material` and
`list_available_materials` SHALL see the materials it created.

#### Scenario: Mock custom material
- **WHEN** the mock creates "Test Alloy" and then sets it
- **THEN** `set_material` succeeds and `list_available_materials` lists it
