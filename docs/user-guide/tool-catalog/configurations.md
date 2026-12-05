# Configuration Tools

Variants of one part: add, activate and delete configurations, keep a
dimension's value to one configuration or apply it to all, and drive sizes
with global variables and equations. Lengths are millimetres.

> **Prerequisite:** An active part document.

**Total tools in this category: 7**

## Read back every time

Each reply reads the part's `configurations` and the `active` one back from
SOLIDWORKS rather than trusting the call. A value set per configuration is
read back in each configuration it went to.

---

### `add_configuration`

Add a configuration, a copy of the active one (or `copy_from`) with the same
dimension values. It is left active unless `activate` is off. A name that
exists is refused.

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `name` | `str` | ✅ | — | The new configuration's name |
| `copy_from` | `str` | ❌ | the active one | The configuration to copy |
| `description` | `str` | ❌ | none | Shown in the ConfigurationManager |
| `activate` | `bool` | ❌ | `true` | Leave the new one active |

```json
{"name": "Long"}
```

---

### `activate_configuration`

Make a configuration the active one; the part rebuilds with its values.

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `name` | `str` | ✅ | — | The configuration (names match ignoring case) |

---

### `delete_configuration`

Delete a configuration. The active one is refused (activate another first),
and so is the last one.

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `name` | `str` | ✅ | — | The configuration to delete |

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
