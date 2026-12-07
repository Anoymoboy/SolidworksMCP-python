# tools/configurations-equations Specification

## Purpose
Lets an agent make variants of a part and drive its sizes: create, switch and
delete configurations, set a dimension in one, several or all configurations,
and add, edit, read and delete global variables and equations. Every change
is read back after a rebuild. Lengths are millimetres.

## Requirements
### Requirement: Configurations can be added, activated and deleted
The server SHALL register `add_configuration` (`name`, optional
`copy_from`, `description`, `activate`, default true), `activate_configuration`
(`name`) and `delete_configuration` (`name`). A new configuration SHALL be
a copy of `copy_from` (default the active configuration). Each reply SHALL
carry the configuration's `name`, the part's `configurations` and the
`active` one, as SOLIDWORKS reads them back. Adding a name that exists,
activating or deleting an unknown name, deleting the active configuration
or the only one SHALL be an error naming the configurations, with nothing
changed.

#### Scenario: A long variant
- **WHEN** a part's `Default` configuration has a 10 mm extrusion and
  `add_configuration` makes `Long`, active
- **THEN** the reply lists `Default` and `Long`, `active` is `Long`, and the
  volume is unchanged until a dimension is set

#### Scenario: Deleting the active configuration
- **WHEN** `delete_configuration` names the active configuration
- **THEN** the response has `status: "error"`, says to activate another
  first, and both configurations remain

### Requirement: Dimension values per configuration
`set_dimension` SHALL accept an optional `configurations`: `this` (the
default, the active configuration, today's behaviour), `all`, or a list of
configuration names. `get_dimension` SHALL accept an optional
`configuration` and return the value in that configuration without changing
the active one. Both SHALL report the value read back. An unknown
configuration name SHALL be an error listing the configurations.

#### Scenario: A value kept to one configuration
- **WHEN** a 10 mm extrusion depth is set to 20 mm in `Long` only, and
  `Default` is activated
- **THEN** `get_dimension` reads 20 in `Long` and 10 in `Default`, and the
  part's volume in `Default` is the 10 mm one

#### Scenario: A value for all configurations
- **WHEN** the depth is set to 15 mm with `configurations: "all"`
- **THEN** `get_dimension` reads 15 in both configurations

### Requirement: Global variables and equations
The server SHALL register `list_equations` (read-only), `add_equation`,
`edit_equation` and `delete_equation`. `list_equations` SHALL return each
entry's `index`, `equation` (its text), `name` (the left-hand side),
`value` (evaluated, in model units: mm for lengths) and `global_variable`.
`add_equation` SHALL take `equation` (SOLIDWORKS syntax, e.g. `"Width" = 40`
or `"D1@Sketch1" = "Width" / 2`), add it for all configurations, rebuild,
and read back the new entry's value.
`edit_equation` and `delete_equation` SHALL take `index` or `name`. An
equation SOLIDWORKS cannot evaluate (unknown name, bad syntax, circular), a
second equation for a name that already has one, and deleting a global
variable other equations use SHALL be errors that leave the model as it was.

#### Scenario: A depth driven by a variable
- **WHEN** a 60 x 40 x 10 mm block's extrusion depth is driven by
  `"D1@Boss-Extrude1" = "Depth"` with the global variable `"Depth" = 10`,
  then `edit_equation` sets `"Depth" = 25`
- **THEN** `list_equations` reads `Depth` 25 and the driven dimension 25,
  and the volume is 60 x 40 x 25 within 0.1 %

#### Scenario: A bad equation
- **WHEN** `add_equation` is given `"D9@Nothing" = 5`
- **THEN** the response has `status: "error"` and `list_equations` is
  unchanged

#### Scenario: Deleting the driver
- **WHEN** the equation driving the depth is deleted by `name`
- **THEN** `list_equations` no longer lists it and the depth keeps its last
  value

#### Scenario: A variable still in use
- **WHEN** `delete_equation` names a global variable another equation uses
- **THEN** the response has `status: "error"` naming the equations that use
  it, and nothing is deleted

### Requirement: Every adapter layer exposes configurations and equations
The base adapter interface, circuit breaker, connection pool, mock adapter
and real adapter SHALL each expose `add_configuration`,
`activate_configuration`, `delete_configuration`, `list_equations`,
`add_equation`, `edit_equation` and `delete_equation`, and
`get_dimension_in_configuration` / `set_dimension_in_configurations`, which
the `get_dimension` / `set_dimension` tools call when the new argument is
given (their existing adapter methods are unchanged). The mock SHALL keep
configurations, per-configuration dimension values and equations in memory
with the same names and errors, evaluating simple equations (numbers,
names and `+ - * /`), so tests run without SOLIDWORKS.

#### Scenario: Mock configurations
- **WHEN** the mock adds `Long`, sets `D1@Boss-Extrude1` to 20 in `Long`
  only and activates `Default`
- **THEN** `get_dimension` reads the old value in `Default` and 20 in `Long`

### Requirement: A configuration can be derived and carry a comment
`add_configuration` SHALL take `derived` (default false) and `comment`. With
`derived` the new configuration SHALL be a child of the configuration it
copies; the reply SHALL read back `parent` (None unless derived) and
`comment`. A derived configuration whose parent does not read back SHALL be
an error naming `delete_configuration`.

#### Scenario: A derived configuration
- **WHEN** `Long` is added to a box with `derived` and a comment
- **THEN** `parent` reads `Default` and `comment` the text given

### Requirement: Display states are listed, added, renamed and applied
The server SHALL register `list_display_states`, `add_display_state`
(`name`), `rename_display_state` (`name`, `new_name`) and
`apply_display_state` (`name`) for the active configuration of a part or an
assembly. Each reply SHALL read back the `configuration`, its
`display_states` and the `active` one (listed first). A name that exists
(on add or rename), an unknown name, a blank name, a drawing, and a call
whose result does not read back SHALL be errors.

#### Scenario: Painted and back
- **WHEN** `Painted` is added to a box, renamed `Blue`, and the first
  display state applied
- **THEN** `Painted` was active after the add, `Blue` replaces it, and the
  first one is active again; applying `Red` is refused as not found

### Requirement: Assemblies have configurations too
`add_configuration`, `activate_configuration` and `delete_configuration`
SHALL work on an assembly as on a part, with the same replies and errors.
Dimension values per configuration, design tables and equations stay
part-only.

#### Scenario: A second assembly configuration
- **WHEN** `add_configuration` makes `Spread` in an assembly
- **THEN** the reply lists `Default` and `Spread`, `active` is `Spread`, and
  `activate_configuration` switches back to `Default`
