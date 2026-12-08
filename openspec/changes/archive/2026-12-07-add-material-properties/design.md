## Context

The pieces exist: `get_material` reads the assigned material and library
(measured live, byref BSTR), `material_library_folders` and `library_files`
find the `.sldmat` files, and `physical_properties` / `user_units` (from
`create_material`) parse a material's SI values into the tool's units.

## Decisions

- **Read the library, not the model.** SolidWorks has no API that returns a
  part's material properties by name; the values live in the `.sldmat`.
  The library named by `GetMaterialPropertyName2` is searched first, then
  every configured library (a library renamed or moved since).
- **Cross-check density with the model.** Mass / volume from the mass
  properties shows that the model really uses the density reported (a
  mass override would show up here too).
- **Report what is missing.** Plastics often have no yield strength; the
  field is left out and named in `missing` rather than reported as 0.
- **Mixin.** The method joins `SolidWorksMaterialLibraryMixin`, which
  already holds the parsing helpers; no new pywin32 base.

## Risks

- A material whose library has since been deleted is refused with the
  names searched, not guessed.
