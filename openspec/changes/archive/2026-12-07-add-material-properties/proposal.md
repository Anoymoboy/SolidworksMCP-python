## Why

`get_material_properties` has been registered since the first release but no
adapter implements it: every call returns `not_supported`. An agent that has
assigned a material cannot read its density, modulus or strength, so it
cannot check a hand calculation, a mass or a simulation input against the
material it actually used.

## What Changes

- `get_material_properties` (optional `configuration`) reads the active
  part's material (`GetMaterialPropertyName2`), finds it in the configured
  material libraries (the user's folders and the install's `sldmaterials`),
  and returns its physical properties from the `.sldmat` file in the tool's
  units: density (kg/m^3), elastic and shear modulus, yield and tensile
  strength (MPa), Poisson's ratio, thermal conductivity, specific heat and
  thermal expansion; plus `missing` for the fields the library leaves out.
- The density is checked against the model: `density_read_kg_m3` is mass /
  volume.
- No material, or a material no configured library holds, is refused.
- The mock reads its canned and created materials the same way.
- Support level: planned → stable.

## Capabilities

### New Capabilities
- `tools/material-properties`: the assigned material's physical properties.

## Impact

- `adapters/solidworks/material_library.py`, the wrapper adapters, the mock,
  `tools/analysis.py`, `support_levels.py`, the error classifier, docs.
