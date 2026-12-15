# Analysis Tools

Use these after a model or assembly already exists. To check a finished build in one
call, use `verify_model`. For individual readings, start with mass properties, then
interference checking, then geometry analysis, then material properties.

> **Prerequisite:** An active model or assembly with solid geometry.

**Total tools in this category: 8**

## Recommended order

1. `verify_model`: one call that checks the model against what you expected
2. `calculate_mass_properties` or `get_mass_properties`
3. `check_interference`
4. `analyze_geometry`
5. `get_material_properties`

## Known limits

- `get_mass_properties` is a compatibility alias for `calculate_mass_properties`.
- These tools do not create or modify geometry.
- In tests and local development, the mock adapter stands in for SolidWorks COM and
  returns canned success/error payloads so the suite can run without a live SolidWorks
  session, this is mostly for CI and testing use cases. Use a real SolidWorks
  installation to validate engineering results.

---

### `calculate_mass_properties`

Measure the active part or assembly's mass properties: volume, surface area, mass, centre of mass and moments of inertia.

**Prerequisite:** Active model with solid geometry

**Parameters:**

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `model_path` | `str?` | — | `None` | Path to the model file |
| `units` | `str` | — | `metric` | Units for mass properties |
| `include_hidden` | `bool` | — | `False` | Include hidden components |
| `reference_coordinate_system` | `str?` | — | `None` | Reference coordinate system alias |

**Sample call:**

```json
{}
```

---

### `get_mass_properties`

Measure the active part or assembly's mass properties: volume, surface area, mass, centre of mass and moments of inertia.

**Prerequisite:** Active model with solid geometry

**Sample call:**

```json
{}
```

---

### `get_component_mass_properties`

Measure each component of the active assembly: mass, volume, density, the
part's material and its centre of mass in assembly coordinates, with
`share_pct` of the assembly's mass and the assembly's total. Give
`components` (names as `list_components` lists them) to measure only those.

```json
{"components": ["bracket-1"]}
```

---

### `override_mass_properties`

Make the active part or assembly report a given mass and/or centre of mass
(Mass Properties > Override Mass / Override Center of Mass), for the active
configuration: a bought-in motor modelled as a simple block can weigh what
the catalogue says. The volume stays the geometry's, and every later mass
reading (`get_mass_properties`, an assembly using the part) sees the
override. `clear` removes both and puts back the computed values. Both are
read back: `before` and `after` give `mass_kg`, `center_of_mass_mm`,
`volume_mm3` and which values are overridden.

```json
{"mass_kg": 1.25, "center_of_mass_mm": [10, 20, 30]}
```

```json
{"clear": true}
```

---

### `check_interference`

Find where the components of the active assembly overlap (Tools > Interference Detection).

**Prerequisite:** Active assembly

**Parameters:**

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `assembly_path` | `str?` | — | `None` | Assembly path alias |
| `check_all_components` | `bool` | — | `False` | Check all components alias |
| `include_hidden` | `bool` | — | `False` | Include hidden components |
| `components` | `List[str]` | ✅ | `` | List of component names to check for interference |
| `tolerance` | `float` | — | `0.001` | Interference detection tolerance in mm |
| `min_volume_mm3` | `float` | — | `0` | Leave out smaller overlaps; they are counted in `below_min_volume` |

**Sample call:**

```json
{
  "components": [],
  "min_volume_mm3": 0.01
}
```

Each entry in `interferences` has the component pair, `volume_mm3`, `box_mm`
(`[xmin, ymin, zmin, xmax, ymax, zmax]` of the overlap, assembly space) and
`center_mm`, `within_one_component` (bodies of one multibody part overlapping
each other, such as an imported board) and `is_fastener`. The reply counts
`between_components` and `within_one_component`. Measured live: two blocks at
the same place overlap by 24,000 mm³, and a two-body part's own 10x10x20 mm
overlap is reported once, inside that part.

---

### `analyze_geometry`

Check the active part's draft against a pull direction, or its wall thickness.

- `draft` reads every face's normals and gives its draft range in degrees
  (positive releases along `pull_direction`, negative against it) and a
  class: `positive`, `negative`, `straddle` (both: it crosses the parting
  line) or `requires_draft` (less than `min_draft_deg` somewhere).
- `thickness` casts a ray inward from one point on each face and gives the
  wall thickness there, the thinnest and thickest, and the faces under
  `min_thickness_mm`. One point per face: a tapering wall reads at that
  point only.

**Prerequisite:** An active part (not an assembly or drawing)

**Parameters:**

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `analysis_type` | `"draft"` or `"thickness"` | ✅ | — | Which analysis |
| `pull_direction` | `[x, y, z]` | draft only | — | The direction the mold opens |
| `min_draft_deg` | `float` | — | `1.0` | Draft: less than this somewhere is `requires_draft` |
| `min_thickness_mm` | `float?` | — | `None` | Thickness: thinner walls are listed in `thin_faces` |
| `limit` | `int` | — | `200` | Most faces to analyze (1-500) |

**Sample call:**

```json
{
  "analysis_type": "draft",
  "pull_direction": [0, 1, 0],
  "min_draft_deg": 1
}
```

On a 40 x 30 x 20 mm block with a 10 mm hole, its walls drafted 5 degrees
about the base, a draft against +Y reads the top 90 (`positive`), the base
and the four walls negative (-90, -5), and the hole 0 (`requires_draft`).
A thickness pass reads 20 mm through the top and base and 16.8 mm from the
hole wall out to a drafted wall.

---

### `get_material_properties`

Report the physical properties of the active part's material: density, modulus, Poisson's ratio, strength.

The values come from the material's library (`.sldmat`), the same ones
SolidWorks and Simulation use: `density_kg_m3`, `elastic_modulus_mpa`,
`shear_modulus_mpa`, `poisson_ratio`, `yield_strength_mpa`,
`tensile_strength_mpa`, `thermal_conductivity_w_mk`, `specific_heat_j_kgk`
and `thermal_expansion_per_k`. `missing` names the fields the library leaves
out (plastics often have no yield strength), and `density_read_kg_m3` is the
model's mass / volume, a check that the part really weighs with that density.
A part with no material is `not_found`.

Live, on a 40 x 30 x 20 mm block: AISI 1020 read density 7900 kg/m^3,
200000 MPa and yield 351.571 MPa with mass / volume 7900; 6061-T6 (SS) read
2700 kg/m^3, 69000 MPa and yield 275 MPa with mass / volume 2700.

**Prerequisite:** Active part with assigned material

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `configuration` | `str?` | — | `None` | Configuration; the active one when omitted |

**Sample call:**

```json
{}
```

---

### `verify_model`

Check the active part or assembly against what you meant to build, one pass/fail check per expected value.
that returns success does not prove the geometry is right; this reads the model back
and compares it with your expectations. Give only the expectations you know: each one
becomes a check. With none, it just reports what it measured.

**Prerequisite:** Active part or assembly

**Parameters (all optional):**

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `mass_kg` | `float?` | `None` | Expected mass in kg (depends on the assigned material) |
| `volume_mm3` | `float?` | `None` | Expected volume, mm³ |
| `bounding_box_mm` | `[x, y, z]?` | `None` | Expected overall size in mm, in model axes |
| `feature_count` | `int?` | `None` | Expected modelling features; sketches, the origin, folders and the three default planes are not counted |
| `solid_body_count` | `int?` | `None` | Expected solid bodies (parts only) |
| `component_count` | `int?` | `None` | Expected top-level components (assemblies only) |
| `mate_count` | `int?` | `None` | Expected unsuppressed mates (assemblies only) |
| `no_interference` | `bool?` | `None` | `true` to require that no components overlap (assemblies only) |
| `relative_tolerance` | `float` | `0.01` | Allowed relative error for mass and volume (0.01 = 1 %) |
| `length_tolerance_mm` | `float` | `0.1` | Allowed error per bounding-box axis, mm |

Unknown parameters are rejected, so a misspelt expectation fails loudly instead of being
skipped.

**Result:** each entry in `checks` has `expected`, `actual`, `tolerance`, `unit` and
`passed`. `passed` is `true`, `false`, or `null` when the value could not be measured,
which never counts as a pass. `verdict` is one of:

- `pass`: every check passed;
- `fail`: at least one check failed;
- `inconclusive`: nothing failed, but something couldn't be measured;
- `report_only`: no expectations were given.

A model that doesn't match still returns `status: "success"`, because the tool itself
worked. `measured` holds everything that was read, including the names of the counted
features.

**Sample call:**

```json
{
  "volume_mm3": 50000,
  "bounding_box_mm": [100, 50, 10],
  "feature_count": 1,
  "solid_body_count": 1
}
```

**Tips:**

- Widen `relative_tolerance` when your hand calculation ignores fillets or chamfers.
- Widen `length_tolerance_mm` when `measured.bounding_box_method` is `assembly_box`.
  SolidWorks' assembly box can be slightly larger than the parts; part boxes are
  measured exactly from each body's extreme points.
- A failing size check whose note says "oriented differently" means the part is the
  right size but was built along different axes. Check which plane each sketch is on.
- With the mock adapter there is no geometry, so volume, size and body checks report
  `null` and the verdict is `inconclusive`.

---
