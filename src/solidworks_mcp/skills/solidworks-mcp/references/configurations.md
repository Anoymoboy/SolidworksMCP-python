# Configurations and equations

Variants of one part and sizes driven by values. Lengths are mm. Adding,
switching and deleting configurations also work on an assembly, where each
configuration keeps its own exploded views; dimension values per
configuration, design tables and equations are part-only.

## Configurations

| Task | Call |
|---|---|
| List them | `list_configurations` |
| Add a variant | `add_configuration` with `name`; `copy_from` copies another configuration, `activate: false` stays where you are |
| A child variant | `add_configuration` with `derived: true` (a child of the one copied); `comment` stores a note |
| Switch | `activate_configuration` with `name` (names match ignoring case) |
| Delete | `delete_configuration`; activate another first, and the last one can't go |
| A size in one variant | `set_dimension` with `configurations: ["Long"]` |
| A size in every variant | `set_dimension` with `configurations: "all"` |
| A size in another variant | `get_dimension` with `configuration` (the active one stays active) |

`set_dimension` without `configurations` changes the active configuration
only, as SOLIDWORKS does. The reply's `values` holds the value read back in
each configuration it went to; a value that doesn't stick (an equation
drives that dimension) is an error.

## Display states

How the active configuration looks (colours, hidden parts, display mode),
kept by name, in a part or an assembly: `list_display_states` (the active
one first), `add_display_state` (it becomes active), `rename_display_state`
and `apply_display_state`. Add one, then change colours with
`set_appearance`; apply the first again to go back.

Check a variant: activate it and run `get_mass_properties` or
`verify_model`; a 60 x 40 mm block 10 mm deep in `Default` and 20 mm in
`Long` measures 24 000 and 48 000 mm³.

## Global variables and equations

- Syntax: `"Name" = expression`, names in double quotes, `+ - * /` and
  brackets. A name with `@` is a dimension's full name
  (`list_model_dimensions`), e.g. `"D1@Boss-Extrude1" = "Depth"`; one
  without is a global variable (`global_variable` in the listing).
- Add the variable first, then the equations that use it.
- `edit_equation` and `delete_equation` take `index` or `name` (the name
  the equation sets). Edit the variable to change every size it drives.
- Refused, with the part unchanged: an unknown name, bad syntax, a loop, a
  second equation for the same name, deleting a variable others still use
  (delete or edit those first).
- Deleting an equation leaves the dimension at its last value.
- Equations apply to every configuration. For a value that differs by
  configuration, use `set_dimension` with `configurations` on a dimension
  no equation drives.
- Sizes shared by several parts: write them to a .txt file, one equation
  per line, and `link_equation_file` each part to it. Link again after
  changing the file; a part that reopens reads it but needs
  `rebuild_model`. The reply names lines the part did not take.

Check: `list_equations` gives each evaluated value; then the volume. A block
60 x 40 mm with `"Depth" = 25` driving its depth measures 60 000 mm³.
