# Proposal

## Why

`set_material` assigns only a material a library already holds. A part
made of something the libraries lack (a supplier's alloy, a measured
density, a plastic grade) could not be given its real mass or its
simulation properties: the only route was the Material dialog by hand.

## What Changes

Two new tools (360 → 362), beside `set_material`:

- **`create_material`**: write a material (density, and optionally elastic
  and shear modulus, Poisson's ratio, yield and tensile strength, thermal
  conductivity, specific heat, thermal expansion) into a material library
  this server owns, optionally starting from a library material's
  properties, and by default assign it to the active part, reading the
  assignment and the density back.
- **`delete_material`**: take a material out of such a library.

`set_material` and `remove_material` no longer report a failure when
`SetMaterialPropertyName2` raises but the material applied (the read-back
decides).

Not in this change: appearance, crosshatch or custom properties of the
material; editing libraries the server did not write.

No breaking changes.

## Capabilities

### New Capabilities
- `tools/custom-materials`: custom materials written to a server-owned
  library, assigned and read back.

## Impact

- A new `adapters/solidworks/material_library.py` mixin; every adapter
  layer and the mock; the tools in `tools/engineering_data.py`.
- A live test; docs, the skill, pitfalls and the API coverage map.
