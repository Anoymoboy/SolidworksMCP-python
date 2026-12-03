# Simulation Tools

Set up, run and read SOLIDWORKS Simulation **linear static** studies on the active
part: material, fixtures, loads and remote loads, gravity, H-adaptive, mesh,
solve and results, and frames (weldments) analysed as beams and trusses. Units
are **N, N/m, MPa (N/mm²) and mm** throughout.

> **Prerequisite:** An active part, and a SOLIDWORKS licence that includes
> Simulation (SOLIDWORKS Premium, Simulation Standard or higher, or the Student
> Edition). `create_study` loads the Simulation add-in when it is not loaded.

**Total tools in this category: 12**

## Recommended order

1. `create_solid_copy`, only for a sheet-metal part the problem wants meshed as
   a solid (Simulation always meshes sheet metal as a shell)
2. `list_faces`: find the faces the fixtures and loads go on (by surface type,
   size, hole or boss, groups of equal faces)
3. `create_study` (`adaptive: "h"` when the problem asks for H-adaptive)
4. `set_study_material` (skip if the part already has the right material)
5. `add_fixture`
6. `add_load` and/or `add_remote_load`
7. `mesh_study` (optional: `run_study` meshes with the defaults)
8. `list_studies`: check the setup
9. `run_study`
10. `get_study_results`, then compare with a hand estimate before reporting;
    `reaction_force_n` should balance the applied loads

## Frames: beams and trusses

A weldment frame (members built with `add_structural_member`) is analysed with
its members as **beams** (bending, axial and torsion) or **trusses** (axial
only: cables, pin-ended rods). Beam ends cannot be fixed or loaded directly, so
a frame is supported and point-loaded through small **solid blocks** its
members touch.

1. Build the frame, then a block (or plate) where each support or point load
   is: a sketch on a plane through the member end and `create_extrusion` with
   `merge_result: false`, so it is its own body touching the end.
2. `set_material` (or `set_study_material` after the study)
3. `create_study`, then `set_study_beams`: every member becomes a beam, the
   blocks stay solid. Name cables and rods with `element: "truss"`, but only
   where both ends meet other members: a truss end does not connect to a
   block, so the study cannot be solved. A cable fixed through a block stays
   a beam (a slender one bends negligibly).
4. `add_fixture` and point `add_load` on the **blocks'** faces (a face on a
   beam is refused)
5. `add_load` with `beams` for a force spread along members (`per_length:
   true` for N/m; the reply gives the newtons each beam carries)
6. `add_gravity` when the problem includes self-weight
7. `run_study`, then `get_study_results`: `beam_stress_mpa` for the members,
   von Mises for the blocks only. Check against beam theory, e.g. a
   cantilever's tip deflection P·L³/(3·E·I) and stress M·c/I.

```json
[
  {"tool": "set_study_beams", "input": {}},
  {"tool": "set_study_beams", "input": {"bodies": [[1024.13, 400, 0]], "element": "truss"}},
  {"tool": "add_fixture", "input": {"faces": [[-10, 0, 0]]}},
  {"tool": "add_load", "input": {"faces": [[1510, 0, 0]], "load_type": "force", "value": 1000, "direction": "Top Plane", "reverse": true}},
  {"tool": "add_load", "input": {"beams": ["pipe 1.5 sch 40(1)[2]"], "load_type": "force", "value": 500, "per_length": true, "direction": "Top Plane", "reverse": true}},
  {"tool": "add_gravity", "input": {}}
]
```

Checked live on a 1500 mm pipe cantilever standing on a fixed plate: reactions
within 0.01 % of the loads, tip deflection +2 to +3 % over beam theory (the
plate's give), worst-case stress +0.7 % over M·c/I and axial stress equal to
P/A. On an benchmark-style three-member frame (a cable, a 4 m main beam and a
cross beam; blocks at both supports and the point load; a total load, a
per-length load and gravity), the reaction matched the loads plus the
weight within 0.03 %, and the peak displacement was 78.2 mm against 75.35 mm
from the file's own study, which fixes and loads its joints directly
(+3.8 %, the blocks' give).

## Known limits

- Linear static studies on parts only: no frequency, buckling, thermal or
  nonlinear studies, no assemblies. Shells are reported
  (`body_treatment: "shell"`) but there is no shell thickness or offset control.
- Loads are force, pressure, remote force and gravity only (no torque, bearing
  or remote moments), uniform. Remote loads are in the global coordinate system.
- Beams: no joint picks (fixtures and point loads go on solid blocks), no
  end releases, and per-length loads measure straight members only (a mitred
  member's length is its longest fibre).
- Adaptive meshing is H-adaptive with SOLIDWORKS' default settings only; no
  p-adaptive. The number of adaptive loops is not readable through the API: the
  results report the final mesh's node and element counts.
- SOLIDWORKS does not read remote-load settings back; check
  `reaction_force_n` in the results instead.
- No mesh controls, plots, reports or probes.
- `set_study_material` also sets the part's material, as SOLIDWORKS' own
  Apply Material does: Simulation cannot report a study's material name, so the
  part's material is what `create_study` and `list_studies` show.
- The mock adapter returns a simple axial estimate on its canned block so tests
  can run without SOLIDWORKS; it is not an engineering result.

---

### `create_study`

Create a linear static study on the active part and make it the active study.
The reply has `adaptive` (the method and, for H-adaptive, the target accuracy,
accuracy bias and maximum loops read back), `body_treatment` (`solid` or
`shell`) and `shell_count`.

**Parameters:**

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `name` | `str` | ✅ | — | Name for the new study |
| `study_type` | `str` | ❌ | `static` | Analysis type: `static` |
| `adaptive` | `str` | ❌ | `none` | `none` or `h` (H-adaptive, default settings; meshes with the standard mesher) |

**Sample call:**

```json
{
  "name": "Static 1",
  "adaptive": "h"
}
```

---

### `set_study_material`

Apply a library material to the study's bodies and to the part. The reply gives
`elastic_modulus_mpa`, `poisson_ratio` and `yield_strength_mpa` from the library.

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `material_name` | `str` | ✅ | — | Exact library name (see `list_available_materials`) |
| `database` | `str` | ❌ | every library | Material library |
| `study` | `str` | ❌ | active study | Study name |

```json
{
  "material_name": "Cast Carbon Steel"
}
```

---

### `add_fixture`

Restrain faces. Every face is resolved (and, for a hinge or roller, checked for
the right surface) before anything is added; the reply lists each face's
`face_id`, `surface` and `area_mm2`.

| `fixture_type` | Holds | Faces |
|----------------|-------|-------|
| `fixed` | every translation and rotation | any |
| `immovable` | translations only (differs from fixed on shells) | any |
| `roller` | movement off the face's plane; it slides in it | planar |
| `hinge` | everything but rotation about the cylinder's axis | cylindrical |

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `faces` | `list` | ✅ | — | `face_id`s from `list_faces`, or `[x, y, z]` points (mm) on the faces |
| `fixture_type` | `str` | ❌ | `fixed` | `fixed`, `immovable`, `roller` or `hinge` |
| `study` | `str` | ❌ | active study | Study name |

```json
{
  "faces": ["pr1:...", "pr1:..."],
  "fixture_type": "hinge"
}
```

---

### `add_load`

A force (N, total over the faces) or a pressure (MPa) on faces. `direction`
`normal` pushes into each face; for a force, a reference plane's name acts along
that plane's normal (Top Plane = +Y). `reverse` pulls instead.

On a frame, give `beams` instead of `faces` for a force spread along whole
members, along a plane's normal: `value` is N on each beam, or N/m with
`per_length` (each beam then carries N/m times its length, and the reply's
`beams` gives `length_mm` and `applied_total_n` for each). Faces on a body the
study treats as a beam are refused.

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `faces` | `list` | one of `faces`, `beams` | — | `face_id`s or `[x, y, z]` points (mm) |
| `load_type` | `str` | ✅ | — | `force` or `pressure` |
| `value` | `float` | ✅ | — | Positive: N for a force (N/m with `per_length`), MPa for a pressure |
| `direction` | `str` | ❌ | `normal` | `normal`, or a reference plane's name (force only; required with `beams`) |
| `reverse` | `bool` | ❌ | `false` | Flip the direction |
| `study` | `str` | ❌ | active study | Study name |
| `beams` | `str` or `list` | one of `faces`, `beams` | — | `all`, or beam names (from `set_study_beams`) and `[x, y, z]` points (mm) on them |
| `per_length` | `bool` | ❌ | `false` | With `beams`: `value` is N/m |

```json
{
  "faces": ["pr1:..."],
  "load_type": "force",
  "value": 1000
}
```

---

### `add_remote_load`

A force acting at a point (which may be off the part), carried to the part
through faces: "(10, 10, 10) N at (50, -50, 50) mm". `rigid` keeps the faces'
shape; `distributed` lets them deform.

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `faces` | `list` | ✅ | — | `face_id`s or `[x, y, z]` points (mm) |
| `force_n` | `list` | ✅ | — | `[Fx, Fy, Fz]` in N, global axes |
| `location_mm` | `list` | ✅ | — | `[x, y, z]` in mm, global coordinates |
| `connection` | `str` | ✅ | — | `rigid` or `distributed` |
| `study` | `str` | ❌ | active study | Study name |

```json
{
  "faces": ["pr1:..."],
  "force_n": [10, 10, 10],
  "location_mm": [50, -50, 50],
  "connection": "distributed"
}
```

---

### `mesh_study`

Solid mesh at SOLIDWORKS' default element size or a given one; reports the
mesher, node and element counts.

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `quality` | `str` | ❌ | `high` | `high` or `draft` |
| `element_size_mm` | `float` | ❌ | default size | Global element size |
| `mesher` | `str` | ❌ | the study's (`standard` when H-adaptive) | `standard`, `curvature` or `blended_curvature` |
| `study` | `str` | ❌ | active study | Study name |

---

### `run_study`

Solve the study. It refuses a study without a material, a fixture or a load,
and meshes with the defaults first when there is no mesh
(`meshed_with_defaults: true`). The reply also has `adaptive`.

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `study` | `str` | ❌ | active study | Study name |

---

### `get_study_results`

Read-only. `displacement_mm` (`max_resultant`, and min/max of `ux`, `uy`, `uz`),
`von_mises_mpa` (nodal min/max), `factor_of_safety` (`min`, SOLIDWORKS'
automatic criterion; `null` when the material has no yield strength),
`reaction_force_n` (the summed reactions `{x, y, z}`, which balance the applied
loads) and `mesh` (`adaptive`, `node_count`, `element_count` of the solved mesh;
after an H-adaptive run, the final loop's). Each min/max comes with the `node`
where it occurs.

A study with beams adds `beam_stress_mpa`, `beam_count` and `body_treatment`.
`beam_stress_mpa` has `axial` (the normal stress along the member at the fibre
SOLIDWORKS reports: P/A under an axial load, M·c/I under bending),
`bending_dir1`, `bending_dir2` and `worst_case`, each a min/max with the
`element` where it occurs. With beams only, `von_mises_mpa` and
`factor_of_safety` are left out (they mean nothing on beam elements); on a mixed
study they are the solid bodies' (`von_mises_scope: "solid bodies"`).

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `study` | `str` | ❌ | active study | Study name |

---

### `set_study_beams`

Treat bodies of a static study as beams, trusses or solids. A new study already
makes weldment members beams and every other body a solid, so the call with no
arguments mostly confirms what the study holds; it also recalculates the
study's joints, which is what connects a beam end to a solid block it touches.
The reply lists every body (`name`, `study_body`, `element` and, for beams and
trusses, `torsional_constant_mm4`, `shear_factor_y`, `shear_factor_z`), plus
`changed`, `beam_count`, `body_treatment` and `joints_recalculated`. *Experimental.*

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `bodies` | `str` or `list` | ❌ | `all` | `all` (the members and any body already a beam), or body names and `[x, y, z]` points (mm) on bodies |
| `element` | `str` | ❌ | `beam` | `beam`, `truss` or `solid` |
| `torsional_constant_mm4` | `float` | ❌ | SOLIDWORKS' value | Torsional constant J (mm⁴), beams and trusses |
| `shear_factor_y` | `float` | ❌ | SOLIDWORKS' value | Shear factor in the section's local y |
| `shear_factor_z` | `float` | ❌ | SOLIDWORKS' value | Shear factor in the section's local z |
| `study` | `str` | ❌ | active study | Study name |

```json
{
  "bodies": ["pipe 1.5 sch 40(1)[2]"],
  "element": "truss"
}
```

---

### `add_gravity`

Self-weight on every body, solids and beams alike, so the summed reaction is the
part's mass times g. Gravity pulls against a reference plane's normal (Top Plane:
down, -Y); `reverse` pulls along it. A study holds one gravity: a second call
replaces it (`replaced: true`). The reply gives `vector_m_s2` as SOLIDWORKS
stored it, in the plane's axes (the third value is along the normal).

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `direction` | `str` | ❌ | `Top Plane` | A reference plane's name |
| `reverse` | `bool` | ❌ | `false` | Pull along the normal instead |
| `acceleration_m_s2` | `float` | ❌ | `9.81` | Size of the acceleration |
| `study` | `str` | ❌ | active study | Study name |

---

### `list_studies`

Read-only. Every study of the active part with its `study_type`, `active`,
`material`, `fixture_count`, `load_count`, `meshed`, `node_count`,
`element_count`, `has_results`, `adaptive` and `body_treatment` (`solid`,
`shell`, `beam` or `mixed`, with `beam_count` when there are beams), plus
`active_study`. It never loads the Simulation add-in: without it the list is
empty and `simulation_loaded` is `false`.

---

### `create_solid_copy`

Simulation always meshes a sheet-metal part as a shell, and the API has no
"treat as solid" switch. This exports the active part to Parasolid (`.x_t`),
imports it as a new part without sheet-metal features, re-applies the material,
saves it and makes it the active document; then create the study on the copy.
Face ids from the original do not carry over: call `list_faces` again. The reply
gives `path`, `parasolid_path`, `material` and `volume_mm3` (`original`,
`copy`), which must match.

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `output_path` | `str` | ❌ | `<name>_solid.sldprt` beside the part | Where to save the copy |
