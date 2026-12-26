# Simulation Tools

Set up, run and read SOLIDWORKS Simulation **linear static**, **frequency** and
**buckling** studies on the active part or assembly: material, fixtures
(symmetry included), loads (torque included) and remote loads, gravity,
H-adaptive, mesh and mesh controls, solve and results (at points and per
component too), listing and removing a study's items, frames (weldments)
analysed as beams and trusses, and contacts, bolts and pins between an
assembly's components. Units are **N, N/m, N·m, MPa (N/mm²), mm and Hz**
throughout.

> **Prerequisite:** An active part or assembly, and a SOLIDWORKS licence that includes
> Simulation (SOLIDWORKS Premium, Simulation Standard or higher, or the Student
> Edition). `create_study` loads the Simulation add-in when it is not loaded.

**Total tools in this category: 43**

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

## Natural frequencies and buckling

`create_study` with `study_type: "frequency"` or `"buckling"` makes the other
two linear study types. Set them up with the same tools as a static study;
`modes` says how many modes to find (default 5 for frequency, 1 for buckling).

- **Frequency:** material and a fixture are enough. `get_study_results` gives
  each mode's `frequency_hz`, `angular_rad_s`, `period_s` and
  `mass_participation` (`x`, `y`, `z`), and the cumulative participation. A
  load is optional and **pre-stresses** the part: compression lowers the
  frequencies and tension raises them (the load tools' reply says so).
- **Buckling:** material, a fixture and a load. `get_study_results` gives each
  mode's `load_factor` and `critical_load_factor`, the lowest positive one:
  the part buckles at the applied loads times it. A negative factor means
  buckling only under the reversed loads (`critical_load_factor` is then
  `null`).

```json
[
  {"tool": "create_study", "input": {"name": "Modes", "study_type": "frequency", "modes": 4}},
  {"tool": "add_fixture", "input": {"faces": [[0, 0, 0]]}},
  {"tool": "run_study", "input": {}},
  {"tool": "get_study_results", "input": {}}
]
```

Check the answer with a hand formula. For a cantilever of length L, section
I and A, density ρ: f₁ = (1.875² / 2π) √(E·I / (ρ·A·L⁴)). For a fixed-free
column: P꜀ᵣ = π²·E·I / (4·L²), so the expected factor is P꜀ᵣ / P.

Checked live with the default mesh on a 20 × 20 × 400 mm steel bar fixed at
one end: f₁ 104.80 Hz against 104.77 Hz, f₁ under 1000 N of compression
103.67 Hz against f₁ √(1 − P/P꜀ᵣ) = 103.55 Hz, and a buckling factor of 43.19
against 43.18. On a 1500 mm pipe as a beam on a fixed plate: a buckling factor
of 29.17 against 29.70, and f₁ 20.30 Hz against 20.41 Hz (the plate's give).
Frames work as in a static study: members as beams, supported and loaded
through solid blocks.

## Assemblies: contacts, bolts and pins

`create_study` works on an assembly as on a part. Every face is then named by
its component and a point in **that part's own coordinates**:
`{"component": "Plate-1", "point_mm": [x, y, z]}`, as `add_mate` takes it.
`list_faces` with `component` lists a component's faces with such points.

1. `create_study` on the active assembly
2. `set_study_material`, with `component` for each part that differs (every
   component when omitted)
3. `add_contact_set` where parts touch but are not glued: touching components
   are **bonded** unless a contact set says otherwise. `no_penetration` lets
   them separate and slide without passing through each other; `free` ignores
   the contact. Frequency and buckling studies solve every contact as bonded.
4. `add_bolt_connector` and `add_pin_connector` for fasteners through holes.
   A bolt needs a contact set between the parts it joins (usually
   `no_penetration`) and a preload above zero; the tool refuses it otherwise,
   since either stops the solve on a SOLIDWORKS dialog.
5. `add_fixture`, `add_load` with component faces, then `run_study`
6. `get_study_results`: `connector_forces` gives each bolt and pin's shear,
   axial force, bending moment and torque, to check against equilibrium.

```json
[
  {"tool": "create_study", "input": {"name": "Lap joint"}},
  {"tool": "add_contact_set", "input": {
    "faces_a": [{"component": "plate_a-1", "point_mm": [90, 25, 10]}],
    "faces_b": [{"component": "plate_b-1", "point_mm": [10, 25, 0]}]}},
  {"tool": "add_bolt_connector", "input": {
    "head_edge": {"component": "plate_b-1", "point_mm": [80, 25, 10]},
    "nut_edge": {"component": "plate_a-1", "point_mm": [30, 25, 0]},
    "shank_diameter_mm": 10}},
  {"tool": "add_fixture", "input": {"faces": [{"component": "plate_a-1", "point_mm": [100, 25, 5]}]}},
  {"tool": "add_load", "input": {"faces": [{"component": "plate_b-1", "point_mm": [20, 25, 10]}],
    "load_type": "force", "value": 1000, "reverse": true}},
  {"tool": "run_study", "input": {}},
  {"tool": "get_study_results", "input": {}}
]
```

Two 100 × 50 × 10 mm plates (material set on the parts) lapped 50 mm, a
10 mm hole in each. Checked live: this lap joint, its load pulling at twice the
bolt's distance from the plates' pivot, gave a bolt axial force of 1996.7 N against
2000 N; a keyed pin carried 1000.0 N of shear and 10.009 N·m of bending against
1000 N and 10 N·m; two bonded 20 × 20 × 200 mm bars gave f₁ 104.80 Hz against
104.77 Hz for one 400 mm bar. A no-penetration contact on two side-by-side
cantilevers loaded on one shared the deflection to within 0.4 % of beam theory.

If a solve fails right after an earlier failed solve (a "Surface-to-surface
bond" message, or `run_study` succeeding with no results), run the study again:
the same setup then solves.

## Known limits

- Linear static, frequency and buckling studies on parts and assemblies,
  steady-state and transient thermal studies (transient on parts only) and
  constant-amplitude fatigue (materials with a library S-N curve, no
  mean-stress correction): no nonlinear or dynamic studies. Assemblies: contacts are bonded, no
  penetration or free only (no friction, shrink fit or virtual wall), connectors
  are bolts and pins only (no springs, bearings, rigid, link or weld
  connectors), and there is no contact pressure (per-component maxima are in
  `component_stress`). `set_study_beams` and `create_solid_copy` work on
  parts only. Frequency studies need a fixture
  (no free-free modes or soft springs) and find modes by count, not up to a
  frequency; mode shapes are not reported. Shells are reported
  (`body_treatment: "shell"`) but there is no shell thickness or offset control.
- Loads are force, pressure, torque, remote force and gravity only (no bearing
  loads or remote moments), uniform. Remote loads are in the global coordinate
  system. There is no bearing load: `AddBearingLoad` crashed SOLIDWORKS when
  given a coordinate system made through the API, so put a force on the half
  of the hole the pin bears on instead.
- Beams: no joint picks (fixtures and point loads go on solid blocks), no
  end releases, and per-length loads measure straight members only (a mitred
  member's length is its longest fibre).
- Adaptive meshing is H-adaptive with SOLIDWORKS' default settings only; no
  p-adaptive. The number of adaptive loops is not readable through the API: the
  results report the final mesh's node and element counts.
- SOLIDWORKS does not read remote-load settings back; check
  `reaction_force_n` in the results instead.
- Mesh controls set an element size and growth ratio only (no layers);
  results at points are displacement and von Mises only, at the nearest node.
  No plots, reports or section clipping.
- Study items are removed and added again, not edited in place.
- `set_study_material` also sets the part's material, as SOLIDWORKS' own
  Apply Material does: Simulation cannot report a study's material name, so the
  part's material is what `create_study` and `list_studies` show.
- The mock adapter returns a simple axial estimate on its canned block so tests
  can run without SOLIDWORKS; it is not an engineering result.

---

### `create_study`

Create a linear static, frequency or buckling study on the active part and
make it the active study. The reply has `adaptive` (the method and, for
H-adaptive, the target accuracy, accuracy bias and maximum loops read back),
`body_treatment` (`solid` or `shell`), `shell_count`, and `modes` (read back)
on a frequency or buckling study.

**Parameters:**

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `name` | `str` | ✅ | — | Name for the new study |
| `study_type` | `str` | ❌ | `static` | `static`, `frequency` or `buckling` |
| `adaptive` | `str` | ❌ | `none` | `none` or `h` (H-adaptive, default settings; meshes with the standard mesher). Static studies only |
| `modes` | `int` | ❌ | 5 (frequency), 1 (buckling) | Modes to find, 1 to 50. Frequency and buckling studies only |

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

Use it right after `create_study`. On a part, a study without fixtures or loads
is made again to take the material (`study_recreated: true`). When that would
remove mesh controls, beam settings or fatigue events, the call is refused and
nothing is changed: create a new study, set its material, then add them.

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `material_name` | `str` | ✅ | — | Exact library name (see `list_available_materials`) |
| `database` | `str` | ❌ | every library | Material library |
| `component` | `str` | ❌ | every component | Assembly only: the component instance to give this material |
| `study` | `str` | ❌ | active study | Study name |

```json
{
  "material_name": "Cast Carbon Steel"
}
```

---

### `add_fixture`

Restrain faces. Every face is resolved (and, for a hinge, roller or symmetry
fixture, checked for the right surface) before anything is added; the reply
gives the fixture's `name` as SOLIDWORKS reads it back and each face's
`face_id`, `surface` and `area_mm2`.

| `fixture_type` | Holds | Faces |
|----------------|-------|-------|
| `fixed` | every translation and rotation | any |
| `immovable` | translations only (differs from fixed on shells) | any |
| `roller` | movement off the face's plane; it slides in it | planar |
| `hinge` | everything but rotation about the cylinder's axis | cylindrical |
| `symmetry` | a half or quarter model's cut faces, as the missing part would | planar |

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `faces` | `list` | ✅ | — | `face_id`s from `list_faces`, or `[x, y, z]` points (mm) on the faces; on an assembly `{"component", "point_mm"}` items |
| `fixture_type` | `str` | ❌ | `fixed` | `fixed`, `immovable`, `roller`, `hinge` or `symmetry` |
| `study` | `str` | ❌ | active study | Study name |

```json
{
  "faces": ["pr1:...", "pr1:..."],
  "fixture_type": "hinge"
}
```

---

### `add_load`

A force (N, total over the faces), a pressure (MPa) or a torque (N·m) on
faces. `direction` `normal` pushes into each face; for a force, a reference
plane's name acts along that plane's normal (Top Plane = +Y). `reverse` pulls
instead. The reply's `name` is the one SOLIDWORKS gives the load.

A torque turns about the common axis of its cylindrical faces: a reference
axis is created through the first one (the reply's `axis`, with `name`,
`created`, `axis_point_mm` and `axis_direction`), or `axis` names an existing
reference axis (required on an assembly). Positive is right-handed about
`axis_direction`; `reverse` turns it the other way. On a whole cylinder the
torque is spread along it: a shaft fixed at one end with the torque on its
whole surface turns T L / (2 G J) at the free end.

On a frame, give `beams` instead of `faces` for a force spread along whole
members, along a plane's normal: `value` is N on each beam, or N/m with
`per_length` (each beam then carries N/m times its length, and the reply's
`beams` gives `length_mm` and `applied_total_n` for each). Faces on a body the
study treats as a beam are refused.

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `faces` | `list` | one of `faces`, `beams` | — | `face_id`s or `[x, y, z]` points (mm); on an assembly `{"component", "point_mm"}` items |
| `load_type` | `str` | ✅ | — | `force`, `pressure` or `torque` |
| `value` | `float` | ✅ | — | Positive: N for a force (N/m with `per_length`), MPa for a pressure, N·m for a torque |
| `direction` | `str` | ❌ | `normal` | `normal`, or a reference plane's name (force only; required with `beams`) |
| `reverse` | `bool` | ❌ | `false` | Flip the direction |
| `study` | `str` | ❌ | active study | Study name |
| `beams` | `str` or `list` | one of `faces`, `beams` | — | `all`, or beam names (from `set_study_beams`) and `[x, y, z]` points (mm) on them |
| `per_length` | `bool` | ❌ | `false` | With `beams`: `value` is N/m |
| `axis` | `str` | ❌ | the faces' axis | Torque only: a reference axis's name |

```json
{
  "faces": ["pr1:..."],
  "load_type": "force",
  "value": 1000
}
```

```json
{
  "faces": ["pr1:..."],
  "load_type": "torque",
  "value": 100
}
```

---

### `add_thermal_load`

On a thermal study (`create_study` with `study_type` `thermal`, steady
state): a fixed `temperature` (degC), `heat_power` (W) or `heat_flux`
(W/m^2) into faces, or `convection` (W/m^2.K) to `ambient_c` degC. A study
needs at least one temperature or convection before `run_study`; faces with
nothing on them are insulated. `get_study_results` then gives
`temperature_c` and `heat_flux_w_m2` (min, max and their nodes).

```json
{"faces": [[10, 5, 100]], "load_type": "heat_power", "value": 10}
{"faces": [[10, 5, 100]], "load_type": "convection", "value": 25, "ambient_c": 20}
```

---

### `set_thermal_transient`

Makes a thermal study transient: temperatures over `total_time_s` in steps
of `time_step_s` (at most 1000 steps), with the whole part starting at
`initial_temperature_c`. Parts only. Add heat and convection with
`add_thermal_load` as for steady state; a transient study needs no fixed
temperature or convection (heat into an insulated part is valid). Calling
it again changes the times and the starting temperature.
`get_study_results` then gives the last step as `temperature_c` and
`heat_flux_w_m2`, with `solution` `transient`, `time_s` and `history`
(each step's `time_s`, `min_c` and `max_c`).

SOLIDWORKS steps backward Euler, so a coarse step lags the exact curve:
live, a steel bar cooling with a 429 s time constant in 50 s steps read
28.8 degC at 1000 s, as backward Euler gives, where the exact curve gives
27.8. Take ten or more steps per time constant.

```json
{"total_time_s": 1000, "time_step_s": 50, "initial_temperature_c": 100}
```

---

### `add_fatigue_event`

Fatigue life under repeated loading. Solve a static study with the load at
its peak, `create_study` with `study_type` `fatigue`, then add one or more
constant-amplitude events: the static study's stresses times `scale`,
repeated `cycles` times, `fully_reversed` (+S to -S), `zero_based` (0 to S)
or `ratio` (minimum / maximum stress is `loading_ratio`).
`strength_reduction_factor` (Kf, above 0 to 1) multiplies the S-N curve's
strengths for the whole study. `run_study` then `get_study_results` gives
`life_cycles`, `damage_percent` (100 is failure) and `load_factor` (how much
the stress could grow for the cycles given), each min and max with nodes.

The S-N curve is the material's. Of the library materials only
`7075-T6 (SN)`, `Ductile Iron (SN)` and `Gray Cast Iron (SN)` have one; set
one of them on the part before creating the static study. Without one
`run_study` says so. The API cannot give a material a curve, and the
mean-stress correction (Goodman, Gerber, Soderberg) is ignored by the solve,
so it is not offered. A life beyond the curve reads the curve's last cycles.

Live, a 7075-T6 (SN) bar at a uniform 250 MPa for 50 000 cycles read a life
of 99 774 cycles (the curve: 100 000), damage 50.1 % and load factor 1.0875
(hand 1.0878).

```json
{"static_study": "Static", "cycles": 50000}
{"static_study": "Static", "cycles": 50000, "loading": "zero_based", "strength_reduction_factor": 0.8}
```

---

## Motion Analysis (mechanisms over time)

Needs SOLIDWORKS Motion (Premium or Simulation). `create_motion_study`
loads the SOLIDWORKS Motion add-in for the session when it is off. Works on
an assembly: fixed components stay put, the others move as the
mates allow (a concentric plus a coincident mate is a hinge), under gravity
and motors.

### `create_motion_study`

A Motion Analysis study of `duration_s` seconds, with `gravity` along an
assembly axis (`-y` by default, null for none). A study of the same name is
reused, with its motors, springs and gravity: only the type and duration change,
and gravity is added when it has none. Asking for another gravity than it has
(or for none) is an error; use a new study name for that.

```json
{"name": "Spin", "duration_s": 1.0, "gravity": "-y"}
```

### `add_motion_motor`

A motor driving `component` from the face at `face_point_mm` (the
component's own part coordinates). A fixed component is refused.

- `motor_type`: `rotary` (default) goes on a cylindrical face and turns the
  part about its axis; `linear` goes on a flat face and moves the part along
  its outward normal.
- `motion`:
  - `constant` (default): `speed_rpm` (rotary) or `speed_mm_s` (linear);
    negative goes the other way.
  - `distance`: `distance_deg` or `distance_mm` (negative the other way),
    from `start_s` (default 0) over `duration_s`, on a smooth ramp
    `d (3x^2 - 2x^3)`, `x = (t - start_s) / duration_s`. Afterwards the motor
    holds the part there.
  - `oscillating`: `amplitude_deg` or `amplitude_mm` at `frequency_hz`. The
    part swings between its start and the amplitude:
    `amplitude (1 - cos 2 pi f t) / 2`.
- `relative_to`: drive it relative to another component; its motion adds to
  that component's.

A field the chosen motion does not take is refused.

Measured live:

| Motor | Result |
|---|---|
| 60 rpm, relative to an arm at 60 rpm | 720 degrees in 1 s |
| -90 degrees from 0.2 s over 0.5 s | 21.75 degrees at 0.36 s, held at 90 after 0.7 s |
| 30 degrees at 2 Hz | 30 degrees at 0.24 s, 0 at 0.48 s |
| Linear, 10 mm/s | 10 mm in 1 s |

```json
{"component": "wheel-1", "face_point_mm": [20, 0, 5], "speed_rpm": 60}
```

```json
{"component": "slider-1", "face_point_mm": [0, 30, 10], "motor_type": "linear",
 "motion": "distance", "distance_mm": 20, "start_s": 0.2, "duration_s": 0.5}
```

### `add_motion_spring`

A linear spring between a face of `component_a` and a face of `component_b`
(points in each component's own part coordinates), rate `stiffness_n_mm`
and unloaded length `free_length_mm`: shorter than the gap pulls the faces
together. No damping. Live, a 0.1872 kg block on 0.01 N/mm stretched 10 mm
swung y0 - 10 + 10 cos(7.309 t) mm within 0.05 mm (T = 2 pi sqrt(m / k) =
0.86 s).

```json
{"component_a": "base-1", "face_point_a_mm": [0, 30, 10], "component_b": "slider-1", "face_point_b_mm": [0, 0, 10], "stiffness_n_mm": 0.01, "free_length_mm": 60}
```

### `add_motion_force`

A constant force of `force_n` newtons on the flat face of `component` at
`face_point_mm` (its own part coordinates), along the face's outward normal:
positive pulls out of the face, negative pushes into it. Live, 1 N on a
0.1872 kg block moved it 2 670.9 mm in 1 s (F t^2 / (2 m)).

```json
{"component": "slider-1", "face_point_mm": [0, 30, 10], "force_n": 1}
```

### `add_motion_torque`

A constant torque of `torque_n_m` turning `component` about the axis of the
cylindrical face at `face_point_mm` (negative for the other way). Unlike a
motor it speeds the part up: live, 0.001 N.m on a hinged 0.098 kg steel
disc (r 20 mm) turned it alpha t^2 / 2, 1 461.4 degrees in 1 s.

```json
{"component": "wheel-1", "face_point_mm": [20, 0, 5], "torque_n_m": 0.001}
```

### `add_motion_damper`

A linear damper between faces of two components, `damping_n_s_mm`. With a
spring it gives a damped swing: live, 5e-4 N.s/mm beside the 0.01 N/mm
spring (damping ratio 0.18) followed the hand curve within 0.05 mm.

```json
{"component_a": "base-1", "face_point_a_mm": [0, 30, 10], "component_b": "slider-1", "face_point_b_mm": [0, 0, 10], "damping_n_s_mm": 0.0005}
```

### `run_motion_study`

Calculates the study: `frames` (25 per second) and `solve_seconds`.

### `get_motion_results`

Each component's `displacement_mm` (its origin, first frame to last),
`rotation_deg` (summed turn, positive the way it first turns),
`average_velocity_mm_s`, `average_speed_rpm` and `frames` (`time_s`,
`origin_mm` in assembly mm, `rotation_deg`), at most `max_samples` rows.
A component turning close to half a turn per frame (above about 600 rpm)
gets a `note`: its count may be wrong.

Live, a disc on a 60 rpm motor turned 72 degrees every 0.2 s (360 in 1 s)
and a free disc fell 4 903.3 mm in 1 s (g t^2 / 2).

```json
{"components": ["wheel-1", "block-1"], "max_samples": 10}
```

Not available: contact and mate reaction forces (the results interfaces
take no settings through the API), torsional springs and time-varying loads.

### `trace_motion_point`

After `run_motion_study`, trace a point fixed to a top-level `component`.
Give `point_mm` as [x, y, z] in the component's own coordinates. Omit it
to follow the component origin. Set `study` to select a study by name.

```json
{"component": "gripper-1", "point_mm": [0, 0, 85], "samples": 51, "reference_mm": [120, 0, 0]}
```

Each row of `path` gives `time_s` and assembly coordinates `x_mm`, `y_mm`,
`z_mm`. The default includes every output frame. Set `samples` to 2 through
1000 for evenly spaced times including both ends. SOLIDWORKS shows the
preceding frame between output times, so positions can repeat. The tool
restores the study time.

`path_length_mm` sums straight lines between returned points.
`bounding_box_mm` gives the minimum and maximum XYZ triples as `min` and
`max`. Supply an assembly point in `reference_mm` to get `max_distance_mm`.
A sparse sample can miss the farthest reach or shorten a curved path.

---

## Flow Simulation (internal flow)

Needs SOLIDWORKS Flow Simulation (its own licence, or the Student Edition).
The fluid fills the part's closed inner space, so a pipe or duct needs lids
(solid caps) over its openings; inlets and outlets go on the lids' inner
faces. Values are SI and pressures absolute. Save the part first: Flow
Simulation keeps its project beside the file. Assemblies work too: faces
are then `{"component": "pipe-1", "point_mm": [x, y, z]}` with the point in
that part's own coordinates.

The fluid and the analysis type (internal or external) are the template's:
`internal_water` is water, internal. The API cannot change either. For air,
external flow or another fluid, run the Flow Simulation wizard once on any
saved part (choose Internal or External and the fluid), then Project >
Create Template and name it (e.g. `external_air`, `internal_air`); give that
name as `template`. Templates are saved in Flow Simulation's template folder
(`C:\ProgramData\COSMOS Applications\Flow Simulation <year>\template`).

### `add_flow_lids`

Closes openings for internal flow: give a point on each flat face around an
opening (a pipe's ring-shaped end face). Each lid covers that face and grows
outward by `thickness_mm` (3 by default); its inner face, in the opening's
old plane, is where inlets and outlets go. The tool checks the part stays
one body and grows outward.

```json
{"face_points_mm": [[10, 0, 0], [10, 200, 0]], "thickness_mm": 3}
```

### `create_flow_project`

An internal-flow project on the open part from the installed
`internal_water` template (or another `.fwp`).

```json
{"name": "Pipe"}
```

### `add_flow_boundary`

`inlet_velocity` (m/s), `inlet_volume_flow` (m^3/s), `inlet_mass_flow`
(kg/s), the same three as `outlet_...`, or a pressure opening:
`environment_pressure`, `static_pressure` or `total_pressure` (Pa). A project
needs one pressure opening. The value is read back.

```json
{"faces": [[2, 0, 1]], "condition": "inlet_velocity", "value": 0.01}
{"faces": [[2, 200, 1]], "condition": "environment_pressure", "value": 101325}
```

`temperature_k` (optional, inlets and pressure openings) sets the
temperature of the fluid coming in, K (293.2 K from the template).

### `set_flow_heat_transfer`

Heat conduction through the part's solid on or off, with the solid's
material from the engineering database (`Metals\Aluminum`,
`Metals\Copper`, `Alloys\Steel Stainless 321`, ...; `Pre-Defined\` is
added). Conduction needs a material.

```json
{"conduction": true, "solid_material": "Metals\\Aluminum"}
```

### `add_flow_heat_source`

Heat into faces: `power` (W) or `heat_flux` (W/m^2); negative cools. On an
outer face the heat reaches the fluid through the solid, so turn
conduction on. Read the result with a `temperature` goal (calculate
`bulk_average` on an outlet: the mixed temperature leaving),
`solid_temperature` on a face, or `get_flow_field`. On the water pipe at
0.01 m/s, 1 W on an aluminium pipe's outside warmed the water 0.294 K
(hand P / (m cp) = 0.309 K).

```json
{"faces": [[15, 100, 0]], "kind": "power", "value": 1}
```

### `add_flow_goal`

A surface goal, the value read after the solve: `static_pressure`,
`total_pressure`, `dynamic_pressure`, `velocity`, `temperature` (the
fluid), `solid_temperature` (`calculate`
average, minimum, maximum or bulk_average) or `volume_flow` / `mass_flow`
(totals; leaving the part is negative).

```json
{"faces": [[2, 0, 1]], "parameter": "static_pressure"}
{"faces": [[2, 200, 1]], "parameter": "volume_flow"}
```

### `run_flow_project` and `get_flow_results`

`run_flow_project` saves the part, resets the computational domain and mesh
to the geometry, solves and returns the goals (`name`, `value`, `unit`);
it refuses a project with no pressure opening or no goal.
`get_flow_results` reads them again. A 10 mm water pipe, 200 mm long, at
0.01 m/s read a 0.697 Pa drop (hand: 32 mu L V / D^2 plus the entrance,
0.70 Pa).

```json
{"project": "Pipe"}
```

### `set_flow_ambient` and external flow

For flow around a part, create the project from an external template, set
the free stream, and put force goals on the part's faces (no inlets or
outlets: `run_flow_project` then needs none). `force_x`/`force_y`/`force_z`
(N) are totals on the faces: drag along the stream, lift across it. On an
internal project the same settings are the starting state.

```json
{"velocity_mps": [0.075, 0, 0]}
```

Air at 0.075 m/s past a 20 mm sphere (Re 99) read a drag of 1.04e-6 N;
the Schiller-Naumann correlation gives 1.17e-6 N (Cd 1.10), about 10 % more.

### `export_flow_plot`

A colour map of a solved quantity on a plane through the part, written as a
PNG: blue (low) to red (high), grey outside the fluid, a colour bar on the
right (top = max; the values come back as `min` and `max`). `plane` xy, yz
or xz at `offset_mm`; `bounds_mm` [u_min, u_max, v_min, v_max] on the
plane's axes in order; `pixels` the longest side (default 200, at most
400). Sampling takes about 0.2 ms a pixel.

```json
{"quantity": "velocity", "plane": "xy", "offset_mm": 0,
 "bounds_mm": [-6, 6, -2, 202], "output_path": "C:\work\pipe_velocity.png"}
```

### `set_flow_mesh`

The global mesh level, 1 (coarse) to 7 (fine), Flow Simulation's default 3.
Solve at two levels: if a result hardly moves, the mesh is fine enough.

```json
{"level": 5}
```

### `get_flow_field`

After a solve: each quantity's minimum and maximum over the fluid and where
they are (mm), and its value at points you give (model mm). Quantities:
pressure, total_pressure, dynamic_pressure (Pa), temperature,
fluid_temperature, solid_temperature (K), density
(kg/m^3), velocity and velocity_x/y/z (m/s), vorticity (1/s). A point in a
wall or outside the part is `in_fluid` false. The default mesh is coarse
(a few cells across a small bore): profiles come out flatter than theory, so
refine before trusting peak values. On the pipe above, the axis pressure
fell 0.155 Pa from y = 100 to 150 mm (hand 0.16 Pa).

```json
{"quantities": ["velocity", "pressure"], "points_mm": [[0, 100, 0], [0, 150, 0]]}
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

### `add_mesh_control`

A finer mesh on `faces` (as for `add_fixture`) or `edges` (`[x, y, z]` mm
points on each edge, or `{component, point_mm}` on an assembly), where stress
concentrates: holes, fillets, notches. `element_size_mm` must be below the
study's global element size; `ratio` (1.1 to 3, default 1.5) is how fast the
elements grow away from the control. The reply reads back the control's
`name`, `element_size_mm`, `ratio` and `entity_count`. The next `mesh_study`
applies it and lists it under `mesh_controls`; on a study that is already
meshed, call `mesh_study` again before `run_study`, with the same
`element_size_mm` if you gave one. The global size is the one `mesh_study` was
given, or SOLIDWORKS' default when it had none (or meshed in another session).

```json
{"faces": [[4.0, 0.0, 2.5]], "element_size_mm": 0.5}
```

---

### `run_study`

Solve the study. It refuses a study without a material or a fixture, and a
static or buckling study without a load (a frequency study needs none). It meshes with the defaults first when there is no mesh
(`meshed_with_defaults: true`), and again when the model has changed since
the mesh was made (`remeshed_for_new_geometry: true`), so a study can be
run again after each design change. A mesh made again keeps the quality,
size and mesher `mesh_study` last set (`mesh_settings_kept: true`). The
reply also has `adaptive`, and `solver_restarted: true` when SOLIDWORKS' solver
stopped working partway and the server started the study again.

What is compared is every solid body's volume, area, centre of mass and
inertia, and on an assembly each component's position too, so a hole that only
moved counts. A change that keeps all of these is not seen, such as a bolt
circle turned on a round flange: call `mesh_study` before `run_study` then.
Do so too when the reply says `mesh_compared: false`: the mesh was made outside
this session, so there is nothing to compare it with. (`null` on a fatigue
study, which has no mesh of its own.)

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `study` | `str` | ❌ | active study | Study name |

---

### `get_study_results`

Read-only. Every result has `study_type`. For a static study:
`displacement_mm` (`max_resultant`, and min/max of `ux`, `uy`, `uz`),
`von_mises_mpa` (nodal min/max), `factor_of_safety` (`min`, SOLIDWORKS'
automatic criterion, which can return `null`),
`reaction_force_n` (the summed reactions `{x, y, z}`, which balance the applied
loads; `null` with `"reactions": false`) and `mesh` (`adaptive`, `node_count`, `element_count` of the solved mesh;
after an H-adaptive run, the final loop's). Each min/max comes with the `node`
where it occurs.

For static solids, pass `{"strength_mpa": 100, "strength_basis": "yield"}`.
The automatic minimum stays unchanged. `factor_of_safety.against_strength`
reports the strength in MPa (`strength_mpa`), its label (`basis`), the peak
stress (`von_mises_max_mpa`) and their ratio (`min`). The ratio is rounded
to four decimal places. Zero or unavailable stress gives `null`. Each
`component_stress` entry also gets a numeric `factor_of_safety` from its
own peak and the same strength. Beams-only studies reject this input.

Without a supplied strength, a missing automatic minimum comes with a
`reason`. If the part library lists tensile strength and no positive yield
strength, `factor_of_safety.against_ultimate` gives the same comparison
with basis `ultimate`. Check that the active part material matches the solved
study. Simulation cannot reliably report the study material. Assemblies
can use different materials, so they have no single library fallback.

The reactions take most of the time on a fine mesh: SOLIDWORKS works them out
at every node, about 20 s per 130 000 nodes (a 309 000-node part took 48.6 s in
all, 2.3 s without them). Pass `"reactions": false` when the balance is already
checked.

A study with beams adds `beam_stress_mpa`, `beam_count` and `body_treatment`.
`beam_stress_mpa` has `axial` (the normal stress along the member at the fibre
SOLIDWORKS reports: P/A under an axial load, M·c/I under bending),
`bending_dir1`, `bending_dir2` and `worst_case`, each a min/max with the
`element` where it occurs. With beams only, `von_mises_mpa` and
`factor_of_safety` are left out (they mean nothing on beam elements); on a mixed
study they are the solid bodies' (`von_mises_scope: "solid bodies"`).

A frequency study gives instead `modes` (`mode`, `frequency_hz`,
`angular_rad_s`, `period_s`, `mass_participation` `{x, y, z}`),
`cumulative_mass_participation` and `mesh`. A buckling study gives `modes`
(`mode`, `load_factor`), `critical_load_factor` (the lowest positive factor, or
`null`) and `mesh`. Neither reports displacements, stresses or reactions.

A study with bolts or pins adds `connector_forces`: for each connector its
`name`, `type` (`bolt` or `pin`), `shear_n`, `axial_n` (signed: positive is
tension), `bending_n_m` and `torque_n_m`.

A static study of an assembly adds `component_stress`: for each component its
`von_mises_max_mpa` (`value` and `node`) and `displacement_max_mm`. The
largest of them is the model's `von_mises_mpa.max`.

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `strength_mpa` | `float` | No | omitted | Positive strength in MPa |
| `strength_basis` | `str` | No | `custom` | Label only. Use `yield`, `ultimate` or `custom` |
| `reactions` | `bool` | No | true | Read summed reactions |
| `study` | `str` | ❌ | active study | Study name |

---

### `probe_study_results`

Read-only. The displacement (`ux`, `uy`, `uz`, `resultant`, mm) and von Mises
stress (MPa) at 1 to 50 `points` of a solved static study: `[x, y, z]` mm on
a part, or `{component, point_mm}` on an assembly (in that part's own
coordinates). Each value is read at the point's nearest mesh node, which the
reply names (`node`, `node_mm`, `distance_mm`); a point farther from every
node than 1 mm, or one element on a coarse mesh, is an error naming it. On a
part a point is looked up on its nearest face, so only that face's nodes are
read (a point inside a body falls back to the whole body). Probe
on a surface rather than inside a body, away from fixtures and sharp
re-entrant corners, where stress depends on the mesh, and add a mesh control
where a value at one place matters. Only a static study with results is read;
any other type is refused (use `get_study_results`), and so is a point
SOLIDWORKS returns no value for.

```json
{"points": [[50.0, 5.0, 0.0], [100.0, 0.0, 0.0]]}
```

---

### `set_study_beams`

Treat bodies of a static, frequency or buckling study as beams, trusses or
solids. A new study already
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
`shell`, `beam` or `mixed`, with `beam_count` when there are beams), and
`modes` on a frequency or buckling study, and on an assembly `contact_set_count`
and `connector_count` (bolts and pins are not counted as loads), plus
`active_study`. It never loads the Simulation add-in: without it the list is
empty and `simulation_loaded` is `false`.

---

### `list_study_setup`

Read-only. Every fixture, load, contact set, connector and mesh control of a
study (`study`, default the active one), each with its `name` as SOLIDWORKS
holds it, `kind` (`fixture`, `load`, `contact_set`, `connector` or
`mesh_control`), `type` (for example `fixed`, `symmetry`, `force`,
`pressure`, `torque`, `remote`, `gravity`, `bolt`, `pin`, `no_penetration`),
`entity_count` and `suppressed`, plus `counts` per kind.

---

### `remove_study_item`

Deletes one item by `name` (from `list_study_setup`; an exact match first,
else ignoring case), then reads the setup back to confirm it is gone. An
unknown name is an error that lists the study's items, and nothing is
removed. To replace a load or fixture, remove it and add the new one. Solved
results stay until the next solve but no longer match the setup: the reply
says so (`results_stale`), and `run_study` must be called again.

```json
{"name": "Force-2"}
```

---

### `add_contact_set`

Set how two touching components of an assembly interact. The reply gives the
set's `name`, `contact_type` as SOLIDWORKS reads it back, `faces_a`, `faces_b`
and the study's `contact_set_count`.

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `faces_a` | `list` | ✅ | — | Faces of one component, `{"component", "point_mm"}` items |
| `faces_b` | `list` | ✅ | — | Faces of another component that touch them, same form |
| `contact_type` | `str` | ❌ | `no_penetration` | `no_penetration`, `bonded` or `free` |
| `study` | `str` | ❌ | active study | Study name |

---

### `add_bolt_connector`

A bolt and nut through coaxial holes in two components. Give a point on the
circular rim of each hole: where the head sits and where the nut sits. It
refuses a bolt without a contact set between the two components, a preload of
0 and a head no wider than the shank. The preload is an axial force (the
tool sets SOLIDWORKS' preload type to axial; its default is a tightening
torque). The reply gives the bolt's `name`, the read-back sizes, preload,
`preload_type` and material, each rim's component and radius, and the
study's `connector_count`.

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `head_edge` | `dict` | ✅ | — | `{"component", "point_mm"}`: a point on the hole rim under the head |
| `nut_edge` | `dict` | ✅ | — | The same on the other component, under the nut |
| `shank_diameter_mm` | `float` | ✅ | — | Shank diameter |
| `head_diameter_mm` | `float` | ❌ | SOLIDWORKS sizes it | Head (and nut) diameter |
| `preload_n` | `float` | ❌ | `1` | Axial preload in N, more than 0 |
| `material` | `str` | ❌ | `Alloy Steel` | Bolt material from the SOLIDWORKS Materials library |
| `study` | `str` | ❌ | active study | Study name |

---

### `add_pin_connector`

A pin through coaxial holes in two components, given the hole walls. A keyed
pin also stops rotation about its axis, so it carries torque. The reply gives
the pin's `name`, `keyed`, the faces and the study's `connector_count`.

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `faces_a` | `list` | ✅ | — | The hole cylinder of one component, `{"component", "point_mm"}` items |
| `faces_b` | `list` | ✅ | — | The coaxial hole cylinder of another component |
| `keyed` | `bool` | ❌ | `false` | No rotation about the pin's axis |
| `study` | `str` | ❌ | active study | Study name |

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
