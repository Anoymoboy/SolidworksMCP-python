# Part Feature Tools

Features most real parts use beyond extrude, revolve and cut, built on the
active part. Inputs are millimetres and degrees; faces are `face_id`s from
`list_faces` or `[x, y, z]` points on them, in mm.

> **Prerequisite:** An active part document.

**Total tools in this category: 13**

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

---

### `add_wrap`

Wrap a closed sketch onto a face, keeping its size measured along the face:
a label or logo on a cylinder. Draw the contours on a plane facing the face
(Top Plane over a cylinder lying along z), close the sketch, then give a
point on the face. `emboss` stands out, `deboss` sinks in and `scribe` only
splits the face. An emboss or deboss is judged by the volume change, a
scribe by the face it adds; a wrap that changes nothing is deleted and
reported.

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `face` | `str` or `[x, y, z]` | ✅ | — | A face_id from `list_faces` or a point on the face, mm |
| `kind` | `str` | ❌ | `emboss` | `emboss`, `deboss` or `scribe` |
| `thickness_mm` | `float` | ❌ | `1` | How far an emboss stands out or a deboss sinks in |
| `reverse` | `bool` | ❌ | `false` | Wrap the other way |
| `sketch` | `str` | ❌ | the last sketch | The sketch to wrap |

```json
{"face": [0, 20, 30], "kind": "emboss", "thickness_mm": 2}
```

A 10 x 10 mm square on a 20 mm-radius cylinder, 2 mm: emboss added 210.000
mm³ and deboss removed 190.000 mm³ (hand 10 x 0.5 rad x (22² − 20²) / 2 and
10 x 0.5 x (20² − 18²) / 2); scribe split the face (measured live).

---

### `pattern_linear`

Repeat features (by name) in a row, or a grid with a second direction. A
direction is a point (mm) on a straight edge, or a reference axis's or plane's
name (along the axis, or the plane's normal). `count` includes the seed. Cuts
and bosses both pattern. If the instances fall off the part nothing changes,
so the pattern is removed and reported: give `reverse` (a reference axis can
point the other way from the one you expect).

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `features` | `list` | ✅ | — | Feature names, e.g. `["Cut-Extrude1"]` |
| `direction` | `str` or `list` | ✅ | — | Edge point, axis or plane name |
| `count` | `int` | ✅ | — | Instances, seed included (2 or more) |
| `spacing_mm` | `float` | ✅ | — | Distance between instances |
| `reverse` | `bool` | ❌ | `false` | Run the other way |
| `direction2`, `count2`, `spacing2_mm` | — | ❌ | — | A second direction (all three) |
| `reverse2` | `bool` | ❌ | `false` | Run the second direction the other way |

```json
{"features": ["Cut-Extrude1"], "direction": "Right Plane", "count": 4, "spacing_mm": 20}
```

A 6 mm hole through a 5 mm plate patterned 4 times at 20 mm removes three
more holes, 3·π·3²·5 = 424.1 mm³ (measured live: 424.115).

---

### `add_hole`

ISO Hole Wizard holes at one or more centres (`points`, mm) on one flat face.
The ends offered are the ones checked live:

| `hole_type` | Size | `end` |
|-------------|------|-------|
| `simple` | `diameter_mm` | `through_all`, or `blind` with `depth_mm` (118° drill point) |
| `counterbore` | `size`, e.g. `M6` (socket head cap screw) | `through_all` |
| `countersink` | `size` (countersunk flat head) | `through_all` |
| `tapped` | `size` (coarse pitch) | `blind` with `depth_mm` and `thread_depth_mm` |

The tool writes SOLIDWORKS' own size strings, uses the ISO tap drill
(D − P) and medium clearance diameters, sets every centre exactly and reads
the centres and SOLIDWORKS' sizes back (`read_back`: tap drill, thread,
counterbore and countersink sizes). A tapped hole is cut at the thread
diameter down to the thread depth, then the tap drill and its drill point,
and carries a cosmetic thread. ANSI sizes, blind counterbores and countersinks
and through tapped holes are not offered yet.

```json
{"points": [[-15, 20, 0], [15, 20, 0]], "hole_type": "tapped", "size": "M6", "end": "blind", "depth_mm": 12}
```

A 10 mm simple hole through a 20 mm block removes π·5²·20 = 1 570.8 mm³
(measured live: 1 570.796); an M6 counterbore through it, 1 073.50 mm³.

---

### `add_cosmetic_thread`

An ISO cosmetic thread of `size` and `length_mm` from a point on a circular
edge (a shaft's end or a hole's rim). The geometry does not change; drawings
show the thread. The reply reads back the callout, the length and the minor
diameter SOLIDWORKS takes from the standard.

```json
{"edge": [60, 10, 0], "size": "M20", "length_mm": 30}
```

---

### `scale_body`

Scale the active part's bodies by `factor` (one number, or `[x, y, z]`)
about the part `origin` or the `centroid`. The volume must change by the
product of the factors, or the scale is reported as not taken. Live, a
20 x 10 x 30 mm box scaled (1, 2, 3) went from 6 000 to 36 000 mm³.

```json
{"factor": 1.02, "about": "origin"}
```

---

### `combine_bodies`

Add, subtract or intersect solid bodies, each named by a point on one of its
faces (build separate bodies with `create_extrusion` and `merge_result:
false`). `add` and `common` take two or more `bodies`; `subtract` keeps
`main_body` and takes the `bodies` away from it. The reply lists the bodies
left (`bodies_after`, with volumes).

```json
{"operation": "subtract", "main_body": [0, 10, 20], "bodies": [[30, 10, 20]]}
```

Two 20 mm cubes overlapping 10 mm: `add` leaves one body of 12 000 mm³,
`subtract` 4 000 mm³ and `common` 4 000 mm³ (measured live).

---

### `split_body`

Split every solid body a reference `plane` passes through, keeping each piece
as a body in the part. The reply lists the bodies and their volumes. A plane
that cuts no body is an error.

```json
{"plane": "Right Plane"}
```

---

### `create_cut_revolve`

Revolve a closed sketch about the centreline drawn in it to remove material
(a groove turned into a shaft). `angle_deg` defaults to 360; `sketch` to the
sketch closed last; `both_directions` revolves the angle each way.

```json
{"sketch": "Sketch2"}
```

A 10 mm wide, 2 mm deep groove in a 20 mm shaft removed 1130.97 mm³, as
pi (10² − 8²) × 10 gives (measured live).

---

### `create_cut_sweep`

Sweep a closed profile sketch along a path to remove material (a channel
or slot that follows a curve, or a thread). The path is a sketch, a 3D
sketch or a curve such as a helix, named as the tree names it. The profile
sits at the path's start; it defaults to the sketch closed last that is not
the path. Or give `circular_diameter_mm` and no profile to sweep a circle.

```json
{"path": "Sketch2", "circular_diameter_mm": 6}
```

A 6 mm circle along a block's edge removed a quarter cylinder, 424.12 mm³
(measured live).

A thread: `create_helix` on a circle at the thread's start, the groove's
section on a plane through the axis, then the helix as the path.

```json
{"path": "Helix/Spiral1", "profile": "Sketch3"}
```

Seven turns of a 4 mm pitch trapezoid on a 16 mm shaft removed 1246.86 mm³,
against 1247 from the section's area times the length of its path
(measured live). A path that is neither a sketch nor a curve is refused,
and the message lists both.

---

### `create_cut_loft`

Loft a cut through two or more closed profile sketches, each on its own
plane (`create_reference_plane`), listed in order (a tapered pocket).

```json
{"profiles": ["Sketch2", "Sketch3"]}
```

A 20 mm square on the face lofted to a 10 mm square 10 mm in removed the
frustum, 2333.33 mm³ (measured live). A loft that misses the part is
deleted and reported as `feature_not_built`.
