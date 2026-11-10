# Simulation Tools

Set up, run and read SOLIDWORKS Simulation **linear static** studies on the active
part: material, fixtures, loads, mesh, solve and results. Units are **N, MPa
(N/mm²) and mm** throughout.

> **Prerequisite:** An active part, and a SOLIDWORKS licence that includes
> Simulation (SOLIDWORKS Premium, Simulation Standard or higher, or the Student
> Edition). `create_study` loads the Simulation add-in when it is not loaded.

**Total tools in this category: 8**

## Recommended order

1. `list_faces`: find the faces the fixtures and loads go on (by surface type,
   size, hole or boss, groups of equal faces)
2. `create_study`
3. `set_study_material` (skip if the part already has the right material)
4. `add_fixture`
5. `add_load`
6. `mesh_study` (optional: `run_study` meshes with the defaults)
7. `list_studies`: check the setup
8. `run_study`
9. `get_study_results`, then compare with a hand estimate before reporting

## Known limits

- Linear static studies on parts only: no frequency, buckling, thermal or
  nonlinear studies, no assemblies, shells or beams.
- Fixtures are fixed only; loads are force or pressure only (no torque,
  gravity, bearing or remote loads), uniform.
- No mesh controls, plots, reports or probes.
- `set_study_material` also sets the part's material, as SOLIDWORKS' own
  Apply Material does: Simulation cannot report a study's material name, so the
  part's material is what `create_study` and `list_studies` show.
- The mock adapter returns a simple axial estimate on its canned block so tests
  can run without SOLIDWORKS; it is not an engineering result.

---

### `create_study`

Create a linear static study on the active part and make it the active study.

**Parameters:**

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `name` | `str` | ✅ | — | Name for the new study |
| `study_type` | `str` | ❌ | `static` | Analysis type: `static` |

**Sample call:**

```json
{
  "name": "Static 1"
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

Fix faces (no translation in any direction). Every face is resolved before
anything is added; the reply lists each face's `face_id`, `surface` and
`area_mm2`.

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `faces` | `list` | ✅ | — | `face_id`s from `list_faces`, or `[x, y, z]` points (mm) on the faces |
| `fixture_type` | `str` | ❌ | `fixed` | `fixed` |
| `study` | `str` | ❌ | active study | Study name |

```json
{
  "faces": ["pr1:...", "pr1:..."]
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

### `mesh_study`

Solid mesh at SOLIDWORKS' default element size or a given one; reports node and
element counts.

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `quality` | `str` | ❌ | `high` | `high` or `draft` |
| `element_size_mm` | `float` | ❌ | default size | Global element size |
| `study` | `str` | ❌ | active study | Study name |

---

### `run_study`

Solve the study. It refuses a study without a material, a fixture or a load,
and meshes with the defaults first when there is no mesh
(`meshed_with_defaults: true`).

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `study` | `str` | ❌ | active study | Study name |

---

### `get_study_results`

Read-only. `displacement_mm` (`max_resultant`, and min/max of `ux`, `uy`, `uz`),
`von_mises_mpa` (min/max) and `factor_of_safety` (`min`, SOLIDWORKS' automatic
criterion; `null` when the material has no yield strength). Each value comes
with the `node` where it occurs.

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `study` | `str` | ❌ | active study | Study name |

---

### `list_studies`

Read-only. Every study of the active part with its `study_type`, `active`,
`material`, `fixture_count`, `load_count`, `meshed`, `node_count`,
`element_count` and `has_results`, plus `active_study`. It never loads the
Simulation add-in: without it the list is empty and `simulation_loaded` is
`false`.
