# Simulation Tools

Set up, run and read SOLIDWORKS Simulation **linear static** studies on the active
part: material, fixtures, loads and remote loads, H-adaptive, mesh, solve and
results. Units are **N, MPa (N/mm²) and mm** throughout.

> **Prerequisite:** An active part, and a SOLIDWORKS licence that includes
> Simulation (SOLIDWORKS Premium, Simulation Standard or higher, or the Student
> Edition). `create_study` loads the Simulation add-in when it is not loaded.

**Total tools in this category: 10**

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

## Known limits

- Linear static studies on parts only: no frequency, buckling, thermal or
  nonlinear studies, no assemblies or beams. Shells are reported
  (`body_treatment: "shell"`) but there is no shell thickness or offset control.
- Loads are force, pressure and remote force only (no torque, gravity, bearing
  or remote moments), uniform. Remote loads are in the global coordinate system.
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

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `faces` | `list` | ✅ | — | `face_id`s or `[x, y, z]` points (mm) |
| `load_type` | `str` | ✅ | — | `force` or `pressure` |
| `value` | `float` | ✅ | — | Positive: N for a force, MPa for a pressure |
| `direction` | `str` | ❌ | `normal` | `normal`, or a reference plane's name (force only) |
| `reverse` | `bool` | ❌ | `false` | Flip the direction |
| `study` | `str` | ❌ | active study | Study name |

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

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `study` | `str` | ❌ | active study | Study name |

---

### `list_studies`

Read-only. Every study of the active part with its `study_type`, `active`,
`material`, `fixture_count`, `load_count`, `meshed`, `node_count`,
`element_count`, `has_results`, `adaptive` and `body_treatment`, plus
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
