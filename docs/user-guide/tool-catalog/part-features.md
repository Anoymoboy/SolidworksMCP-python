# Part Feature Tools

Features most real parts use beyond extrude, revolve and cut, built on the
active part. Inputs are millimetres and degrees; faces are `face_id`s from
`list_faces` or `[x, y, z]` points on them, in mm.

> **Prerequisite:** An active part document.

**Total tools in this category: 3**

## Judged by the change they make

Each tool measures the part's volume and solid body count before and after
the feature and returns them as `change` (with `measured_change`, which adds
the bounding box, as the extrude and cut tools give). A feature SOLIDWORKS
builds that changes neither is deleted and reported as an error
(`feature_not_built`), so the tree never keeps a feature that did nothing.
Check `volume_delta_mm3` against a hand estimate.

---

### `add_shell`

Hollow the part to `thickness_mm` walls, leaving `faces_to_remove` open (none:
a closed hollow part). Walls grow inside the part unless `outward`. A wall of
half the part's thinnest size or more is refused.

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `faces_to_remove` | `list` | ❌ | none | Faces left open |
| `thickness_mm` | `float` | ✅ | — | Wall thickness |
| `outward` | `bool` | ❌ | `false` | Walls outside the part |

```json
{"faces_to_remove": [[0.0, 30.0, 0.0]], "thickness_mm": 2}
```

A 50 x 40 x 30 mm block shelled 2 mm inward with its top removed keeps
50·40·30 − 46·36·28 = 13 632 mm³ (measured live: 13 632).

---

### `add_draft`

Taper `faces` by `angle_deg` about a `neutral` planar face (a face id or point)
or reference plane: the neutral face keeps its size. By default the faces lean
outwards, adding material; `reverse` leans them in. The reply's `material`
says which way it went.

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `faces` | `list` | ✅ | — | Faces to draft |
| `neutral` | `str` or `list` | ✅ | — | Neutral face or plane name |
| `angle_deg` | `float` | ✅ | — | Above 0, below 90 |
| `reverse` | `bool` | ❌ | `false` | Lean the faces inwards |

---

### `add_rib`

A thin web from an open sketch contour: draw a line across the walls (across
the inside corner of an L for a gusset) on a plane through them, close the
sketch, then call `add_rib`. The rib grows in the sketch plane until it meets
the walls (`direction: "normal"` grows it out of the plane). If nothing is
built, try `reverse_material`.

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `thickness_mm` | `float` | ✅ | — | Rib thickness |
| `both_sides` | `bool` | ❌ | `true` | Centre the thickness on the line |
| `direction` | `str` | ❌ | `parallel` | `parallel` or `normal` |
| `reverse_material` | `bool` | ❌ | `false` | Grow the other way |
| `sketch` | `str` | ❌ | the last sketch | The sketch with the rib's line |
