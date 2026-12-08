# Design

## Probe Findings

Measured on SOLIDWORKS 2025, 2026-12-07
(`spikes/materials/probe_custom_material.py`): a 40 x 30 x 20 mm block
(24 cm^3).

- No API creates a material. A material is a `<material>` element in a
  `.sldmat` library (UTF-16 XML; SI values: Pa, kg/m^3, W/(m K), J/(kg K),
  1/K).
- `SetMaterialPropertyName2(config, database, name)` resolves `database`
  by name among the libraries in the configured material folders
  (`swFileLocationsMaterialDatabases`); a full path is reduced to its file
  name, so a library outside those folders is ignored.
- A new `Probe Materials.sldmat` written into the configured
  `Custom Materials` folder was found at once, without a restart: density
  2000 gave 48 g. After the file was rewritten (density 4000, a second
  material at 3000) the second read 72 g and the first 96 g, so SolidWorks
  re-reads the file on each assignment.
- On this session `SetMaterialPropertyName2` raised "The server threw an
  exception" on every call, including ones that applied (AISI 1020 read
  back at 189.6 g; the removal read back empty).

## Decisions

### D1. Only server-owned libraries are written

The library goes into the first configured material folder that is not
the install's built-in `sldmaterials` folder (none configured is an
error). A library file the server writes carries a marker comment; an
existing file without it (the user's own `Custom Materials`, the
built-in libraries) is never written, and naming it is refused. The
default library is `MCP Materials`. The file is re-rendered whole from
its parsed materials, so its shape stays the server's.

### D2. Starting from a library material

`based_on` copies every physical property of a library material (found
in any configured library); the values given replace those copied. With
no `based_on`, the density is required.

### D3. Assigned and read back

By default the new material is assigned to the active part through the
`set_material` route; the reply then carries the material read back and
the density measured from mass / volume. A name already in the library is
refused unless `replace` is set.

### D4. The read-back decides for SetMaterialPropertyName2

The call's own exception is ignored in `set_material`, `remove_material`
and here: what `GetMaterialPropertyName2` reads afterwards is the result.
