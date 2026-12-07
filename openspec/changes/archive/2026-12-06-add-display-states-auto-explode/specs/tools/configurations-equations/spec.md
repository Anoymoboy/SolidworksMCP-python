## ADDED Requirements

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
