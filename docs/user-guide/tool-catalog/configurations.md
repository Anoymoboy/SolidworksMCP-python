# Configuration Tools

Variants of one part or assembly: add, activate and delete configurations, keep a
dimension's value to one configuration or apply it to all, and drive sizes
with global variables and equations. Lengths are millimetres.

> **Prerequisite:** An active part document; adding, activating and
> deleting configurations also work on an assembly (each assembly
> configuration keeps its own exploded views, see `add_exploded_view`).

**Total tools in this category: 17**

## Read back every time

Each reply reads the model's `configurations` and the `active` one back from
SOLIDWORKS rather than trusting the call. A value set per configuration is
read back in each configuration it went to.

---

### `add_configuration`

Add a configuration, a copy of the active one (or `copy_from`) with the same
dimension values. It is left active unless `activate` is off. A name that
exists is refused. `derived` makes it a child of that configuration (a
derived configuration, shown under it); the reply reads its `parent` and
`comment` back.

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `name` | `str` | ✅ | — | The new configuration's name |
| `copy_from` | `str` | ❌ | the active one | The configuration to copy |
| `description` | `str` | ❌ | none | Shown in the ConfigurationManager |
| `activate` | `bool` | ❌ | `true` | Leave the new one active |
| `derived` | `bool` | ❌ | `false` | Make it a child of the configuration copied |
| `comment` | `str` | ❌ | none | A comment stored on the configuration |

```json
{"name": "Long"}
```

A derived "Long" on a box read back parent Default and its comment
(measured live).

---

### `activate_configuration`

Make a configuration the active one; the part rebuilds with its values.

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `name` | `str` | ✅ | — | The configuration (names match ignoring case) |

---

### `verify_configuration_poses`

Save, close and reopen the active assembly, then check every configuration
comes back in the pose it was saved in. Give configurations their own poses
with `edit_mate` and `configurations: "this"` (a mate's distance or angle in
the active configuration only), or `set_component_transform` while one is
active (a free component's place belongs to the active configuration). Each
configuration's component placements are read before saving and after
reopening; `changed` lists the components that moved, saved against
reopened, and `all_match` says whether there were none. The configuration
active before is active again afterwards. An assembly never saved is
refused (save it with `save_file` first).

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `tolerance_mm` | `float` | ❌ | `0.01` | How far a component may sit from its saved place and still match |

```json
{}
```

Three blocks, the second held 30 mm from the first by a distance mate set
to 60 mm in `PoseB` only and the third moved 300 mm up in `PoseB`, reopened
with both poses intact (measured live).

---

### `delete_configuration`

Delete a configuration. The active one is refused (activate another first),
and so is the last one.

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `name` | `str` | ✅ | — | The configuration to delete |

---

## Display states

A display state keeps how the model looks (appearances, hidden or shown
components, display mode) by name, apart from its geometry; a configuration
can have several. These tools work on the active configuration of a part or
an assembly, and each reply reads the `display_states` back with the
`active` one first.

### `list_display_states`

List the active configuration's display states. Read-only.

### `add_display_state` / `rename_display_state` / `apply_display_state`

`add_display_state` adds one by `name` and makes it active (a name that
exists is refused). `rename_display_state` renames `name` to `new_name`.
`apply_display_state` makes `name` the active one; an unknown name is
refused with the names there are.

```json
{"name": "Painted", "new_name": "Blue"}
```

On a box, "Painted" was added and became active, was renamed "Blue", and
the first display state was applied again (measured live).

---

## Dimensions per configuration

`set_dimension` and `get_dimension` (see [Modeling](modeling.md)) take a
configuration:

- `set_dimension` with `configurations`: `"this"` (the active one, as without
  it), `"all"`, or a list of names. The reply's `values` holds the value read
  back in each.
- `get_dimension` with `configuration`: the value in that configuration; the
  active one stays active.

```json
{"name": "D1@Boss-Extrude1", "value": 20, "configurations": ["Long"]}
```

A 60 x 40 mm block extruded 10 mm, with the depth set to 20 mm in `Long`
only, measures 48 000 mm³ in `Long` and 24 000 mm³ in `Default`.

---

## Global variables and equations

An equation reads `"Name" = expression`, names in double quotes and lengths in
mm. A name without `@` is a global variable (`"Width" = 60`); a dimension's
full name drives that dimension (`"D1@Sketch1" = "Width"`;
`list_model_dimensions` gives the names). `+ - * /` and brackets work.
Equations apply to every configuration; for a value that differs by
configuration use `set_dimension` with `configurations`.

Each change rebuilds the part and reads the equations back. An equation
SOLIDWORKS cannot evaluate (an unknown name, bad syntax, a circular
reference) is an error and leaves the part as it was.

### `list_equations`

Read-only. `equations` lists each entry's `index`, `equation` (its text),
`name` (what it sets), `value` (evaluated, mm for lengths) and
`global_variable`; `count` is how many.

### `add_equation`

Add a global variable or an equation, then rebuild. A second equation for the
same name is refused (change it with `edit_equation`).

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `equation` | `str` | ✅ | — | E.g. `"Width" = 60` |

```json
{"equation": "\"D1@Sketch1\" = \"Width\""}
```

### `edit_equation`

Replace an equation's text, by `index` or `name`. The text is read back; one
SOLIDWORKS drops is an error and the equation is unchanged. `previous` holds
the old text.

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `equation` | `str` | ✅ | — | The new text, e.g. `"Width" = 80` |
| `index` | `int` | one of | — | The equation's index |
| `name` | `str` | one of | — | The name it sets, e.g. `Width` |

### `delete_equation`

Delete an equation by `index` or `name`. Dimensions it drove keep their last
value. A global variable other equations use is refused; delete or edit those
first.

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `index` | `int` | one of | — | The equation's index |
| `name` | `str` | one of | — | The name it sets |

### `link_equation_file`

Link the part's equations to an external `.txt` file, one equation per line
(`"Depth"= 30`), so several parts can share one set of sizes. Linking brings
in the file's equations and takes its values; an equation the part already
has takes the file's text. Call it again after the file changes to read it
again. A linked part also reads the file when it opens (`rebuild_model` then
moves the dimensions). An equation added with `add_equation` while linked is
not written to the file. `not_taken` names lines the part did not take (a
dimension it does not have, or bad syntax). `link: false` unlinks; the
equations stay. `list_equations` reports the `linked_file`.

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `file_path` | `str` | to link | — | The `.txt` file of equations |
| `link` | `bool` | ❌ | `true` | Link and read the file; `false` unlinks |

```json
{"file_path": "C:/work/arm/sizes.txt"}
```

A block whose depth `"Depth" = 10` drove went to 30 mm, then 45 mm, as the
linked file changed (24 000, 72 000 and 108 000 mm³, measured live).

## Design tables

A design table is an Excel sheet inside the part: a column per dimension and
a row per configuration. SOLIDWORKS makes a configuration for each row and
drives its dimensions from the sheet. These tools need Microsoft Excel
installed and licensed; without it they fail with `excel_unavailable`.

### `create_design_table`

Make the table from dimension full names (`list_model_dimensions`) and a row
per configuration. Each configuration's values are read back by activating
it.

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `parameters` | `List[str]` | ✅ | — | Dimension full names, one per column |
| `rows` | `List[object]` | ✅ | — | `{"configuration": "Short", "values": [10]}`, mm, one value per parameter |

```json
{"parameters": ["D1@Boss-Extrude1"],
 "rows": [{"configuration": "Short", "values": [10]},
          {"configuration": "Medium", "values": [20]},
          {"configuration": "Long", "values": [30]}]}
```

A 60 x 40 mm block made this way read 24 000, 48 000 and 72 000 mm³ in its
three configurations (measured live).

### `read_design_table`

The table's `parameters` and `rows` as the sheet holds them; `exists` is
false when the part has none. No parameters.

### `edit_design_table`

Change values (`cells`, by configuration and parameter) or add rows
(`add_rows`, new configurations). Rows are never removed here: delete a
configuration with `delete_configuration`.

```json
{"cells": {"Long": {"D1@Boss-Extrude1": 40}},
 "add_rows": [{"configuration": "XL", "values": [50]}]}
```

### `delete_design_table`

Delete the table; the configurations stay with their values. No parameters.

