# Configuration Tools

Variants of one part: add, activate and delete configurations, and keep a
dimension's value to one configuration or apply it to all. Lengths are
millimetres.

> **Prerequisite:** An active part document.

**Total tools in this category: 3**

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
