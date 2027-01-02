# Simulation (linear static, frequency and buckling studies)

The simulation tools drive SOLIDWORKS Simulation on the active part or
assembly. They
need a licence that includes Simulation; `create_study` loads the add-in
(a few seconds the first time). If a tool answers
`error_type: simulation_unavailable`, tell the user to enable SOLIDWORKS
Simulation under Tools > Add-ins.

## Units

| Quantity | Unit |
| --- | --- |
| Force (`add_load`, `load_type: force`) | N, the **total** over all the faces |
| Pressure (`add_load`, `load_type: pressure`) | MPa (= N/mm2), on each face |
| Torque (`add_load`, `load_type: torque`) | N·m, about the faces' axis |
| Remote load (`add_remote_load`) | `force_n` in N, `location_mm` in mm, global axes |
| Element size, mesh-control size, displacement, probe points | mm |
| Stress, elastic modulus, yield strength | MPa |
| Natural frequency | Hz (also rad/s and period in s) |
| Buckling load factor | none: buckling load = applied loads x factor |
| Connector forces | N (shear, axial), N·m (bending, torque) |

## The workflow

0. **Sheet metal and "solid mesh".** A sheet-metal part always meshes as a
   shell (`create_study` replies `body_treatment: "shell"`). If the problem
   says to use a solid mesh, call `create_solid_copy` first: it opens a
   plain solid copy (same volume, same material) and makes it active. Do
   everything below on the copy, starting with a fresh `list_faces`.
1. **Faces first.** Call `list_faces` and pick by geometry, not coordinates:
   - "the bolt holes", "the two cylindrical faces": a `groups` entry of
     `internal` cylinders;
   - "the annular / ring-shaped face": a plane with `loop_count` 2;
   - "the end face", "the top": a plane by its `normal` and position.
   Use the `face_id`s; a `point_on_face_mm` also works.
2. `create_study` with a name. It becomes the active study, so later calls can
   leave `study` out. "H-adaptive" in the problem: `adaptive: "h"` (SOLIDWORKS'
   default settings; the standard mesher is then used).
3. `set_study_material` with the exact library name (`list_available_materials`
   finds it), **before** adding fixtures and loads. It sets the part's
   material and gives it to the study, and replies with the elastic modulus
   and yield strength you need for the hand check. Skip it only when the
   part's material (see `create_study`'s `material`) is already right - a
   study takes the material the part had when it was created, so a later
   `set_material` does not reach it. Mesh controls, `set_study_beams` changes
   and fatigue events come after the material too: a study with those and no
   fixtures or loads refuses a new material, which would remove them.
4. `add_fixture` on the restrained faces, with the type the problem names:
   `fixture_type: "fixed"` (default; no translation or rotation) or
   `"immovable"` (no translation, rotation free). They differ only on shells
   - a sheet-metal part meshes as shells - where "immovable" pins an edge and
   "fixed" clamps it; using the wrong one there gives a wrong answer.
   `"hinge"` (fixed hinge) goes on cylindrical faces - holes or pins - and
   lets them turn about their axis; `"roller"` (roller/slider) goes on flat
   faces and lets them slide in their plane. Several holes in one hinge: one
   call with all their face ids.
5. `add_load`:
   - a force normal to the faces: `direction: "normal"` (default) pushes into
     each face; `reverse: true` pulls;
   - a force along a plane's normal: `direction: "Top Plane"` acts along +Y
     (Front: +Z, Right: +X); `reverse: true` for the opposite way;
   - a pressure: `load_type: "pressure"`, `direction` normal only.
   - a force given with a point ("(10, 10, 10) N at (50, -50, 50) mm"):
     `add_remote_load` with `force_n`, `location_mm` and the `connection`
     the problem names (`rigid` or `distributed`).
   Read the reply's `faces`: right surfaces, right areas?
6. Optional `mesh_study` (`quality`, `element_size_mm`). Without it,
   `run_study` meshes at the default size with high-quality elements, which is
   what "use default size, high quality elements" means.
7. `list_studies`: material set, `fixture_count` and `load_count` as expected.
8. `run_study`. It refuses a study without a material, fixture or load.
   Save the part before the first solve (`save_part`): the results then
   stay beside the part, and a later save does not stop to ask whether to
   copy them.
   To compare designs, change the part (`add_rib`, `set_dimension`, ...) and
   call `run_study` again on the same study: it meshes again for the new
   shape (`remeshed_for_new_geometry`) with the quality, size and mesher
   `mesh_study` last set (`mesh_settings_kept`), and the fixtures and loads
   stay on their faces. Call `mesh_study` yourself when the reply says
   `mesh_compared: false` (a mesh from another session), or after a change
   that keeps every body's volume, area, centre of mass and inertia (a bolt
   circle turned on a round flange).
   Judge each result against the limits before the next
   change. When thinning a part to save weight, stop at the first size that
   fails and go back one; a thin web or gusset in compression also needs a
   buckling study, which a static study does not replace.
9. `get_study_results`: `displacement_mm.max_resultant.value` (mm),
   `von_mises_mpa.max.value` (MPa, nodal), `factor_of_safety.min`;
   `reaction_force_n` (summed reactions) and `mesh` (final node and element
   counts, after any adaptive loops). The reactions are the slow part:
   SOLIDWORKS works them out at every node, about 20 s per 130 000 nodes. On a
   fine mesh, once the balance is checked, re-read with `reactions: false`.
   Results of an older geometry are refused (`results_outdated`): `run_study`,
   then read again. With `geometry_since_solve: "unknown"` (solved by hand or
   in another session) nobody checked: `run_study` first if the model may have
   changed, and don't report them as the present design's.

For static solids, pass a positive `strength_mpa` to `get_study_results`.
Use `strength_basis` to label it yield, ultimate or custom (default).
Read `factor_of_safety.against_strength.min` for strength divided by peak
von Mises stress. Each assembly component uses its own peak. Zero stress
gives null. Omit the strength for beams-only studies.

If the automatic minimum is null, read `factor_of_safety.reason` when no
strength was supplied. A part with tensile strength and no yield strength
also gives `factor_of_safety.against_ultimate.min`. Verify that the active
part's library material matches the solved study before using that ratio.

## Check before reporting

A study with the wrong face still solves. Estimate the answer by hand first:

- axial bar: stretch = F L / (E A), stress = F / A;
- cantilever, end load: tip deflection = F L^3 / (3 E I), I = b h^3 / 12;
- a result 10x off, or the wrong sign of the main displacement, means a wrong
  face, direction or unit. Re-read the `faces` in the fixture and load replies.
- `reaction_force_n` must be equal and opposite to the total applied force
  (remote loads included - SOLIDWORKS does not read their settings back, so
  this is how to confirm one).

Peak von Mises stress sits at a fixed edge or a sharp corner and grows as the
mesh is refined (a singularity); displacement is the reliable number to
compare.

## Frames: beams and trusses

Weldment members are analysed as beams (bending, axial, torsion) or trusses
(axial only). SOLIDWORKS connects a beam end to a solid body it touches once
the study's joints are recalculated, which `set_study_beams`, `add_fixture`,
`add_load`, `mesh_study` and `run_study` do. Joints themselves cannot be
picked, so:

1. Support and point-load blocks: for each member end that is fixed or takes
   a point load, sketch a rectangle on a plane through the end (a reference
   plane at the end's offset) and `create_extrusion` with
   `merge_result: false` (its own body), 10 mm or so thick, touching the
   end.
2. `set_material` on the part, `create_study`, `set_study_beams` with no
   arguments: check `bodies` - members `beam`, blocks `solid`,
   `body_treatment: "mixed"`, `joints_recalculated: true`.
3. Trusses: `set_study_beams` with the member's name (from the reply) or a
   point on it, `element: "truss"`. Section values (`torsional_constant_mm4`,
   shear factors) only when the problem gives them. A truss end does not
   connect to a solid block: a cable whose end is fixed or loaded through a
   block must stay a beam (slender, it bends negligibly), or the study is a
   mechanism and the solver runs without end. Say so when reporting.
4. `add_fixture` on each support block's outer face; point loads with
   `add_load` on a load block's face, `direction` a plane's name.
5. Distributed loads: `add_load` with `beams` (names, points or `"all"`),
   `load_type: "force"`, `direction` a plane's name and `per_length: true`
   for N/m. Check `applied_total_n` = N/m x length (mm) / 1000.
6. `add_gravity` (default Top Plane, down) for self-weight; the reaction is
   then the part's total mass x 9.81, blocks included.
7. `run_study`; `get_study_results`: `beam_stress_mpa.worst_case` is the
   beams' stress, `axial` the normal stress along the member (P/A under
   tension or compression alone). On a mixed study `von_mises_mpa` is the
   blocks' only (`von_mises_scope`).

Checks: reactions equal the applied loads; a cantilever's tip deflection
F L^3 / (3 E I) or w L^4 / (8 E I), a few percent more from the block's give;
stress M c / I. Blocks add stiffness and mass a real joint would not: keep
them small, and say so when reporting.

## Natural frequencies and buckling

`create_study` with `study_type: "frequency"` or `"buckling"`; `modes` is how
many modes to find (1-50; default 5 and 1). Everything else is set up as for
a static study, including frames (beams on solid blocks).

- **Frequency.** Material and a fixture; `run_study` needs no load. A load
  is optional and pre-stresses the part: compression lowers the frequencies,
  tension raises them (the load tools' reply says so). Add one only when the
  problem says the part is loaded while it vibrates.
  `get_study_results`: `modes` (`mode`, `frequency_hz`, `angular_rad_s`,
  `period_s`, `mass_participation` `{x, y, z}`) and
  `cumulative_mass_participation`. Square or round sections have two modes
  at the same frequency (bending both ways): report the first.
- **Buckling.** Material, a fixture and the load. `get_study_results`:
  `modes` (`mode`, `load_factor`) and `critical_load_factor`, the lowest
  positive factor. The buckling load is the applied loads times it; with a
  1000 N load and a factor of 43.2 the part buckles at 43 200 N. If every
  factor is negative (`critical_load_factor` null), the part buckles only
  under the reversed load: say so rather than reporting a negative load.
- No displacements, stresses or reactions are reported for these types:
  mode shapes are normalized, so their size means nothing.

Checks:

- cantilever, first frequency: f1 = (1.875^2 / (2 pi)) sqrt(E I / (rho A L^4))
  (L in m, E in Pa, rho in kg/m3; mode 2 of a fixed-free beam is 6.27 x f1);
- a pre-stressed frequency: f1 sqrt(1 - P / P_cr) under compression P;
- fixed-free column: P_cr = pi^2 E I / (4 L^2); pinned-pinned: pi^2 E I / L^2;
  the expected factor is P_cr / P.

Live, the default mesh was within 0.1 % of these on a slender solid bar, and
within 2 % on a pipe beam standing on a fixed plate (the plate's give).

## Thermal (steady state)

`create_study` with study type thermal, `set_study_material`, then
`add_thermal_load` instead of fixtures and loads: a temperature (degC) or
convection (W/m^2.K to an ambient degC) where heat leaves, and heat power
(W) or heat flux (W/m^2) where it comes in. Faces with nothing on them are
insulated. `run_study` refuses a study with no temperature or convection.
`get_study_results` gives the temperatures (degC) and heat flux (W/m^2).
Check: a bar held at T0 at one end with power P into the other reaches
T0 + P L / (k A).

Over time (a part only): `set_thermal_transient` with the total time, the
time step and the starting temperature, after the thermal loads. It needs
no fixed temperature or convection. `get_study_results` adds the history,
each step's time and lowest and highest temperature. The solver steps
backward Euler, so take ten or more steps per time constant. Check: a small
part cooling by convection follows T_amb + (T0 - T_amb) / (1 + dt / tau)^n
with tau = rho c V / (h A).

## Fatigue

For a life in cycles or the damage after N cycles: solve a static study
with the load at its peak, then `create_study` with study type fatigue and
`add_fatigue_event` naming that static study, the cycles and the loading
(fully reversed, zero based or a stress ratio). The material needs an S-N
curve: of the library materials only 7075-T6 (SN), Ductile Iron (SN) and
Gray Cast Iron (SN) have one, so set one of them before the static study.
There is no mean-stress correction. `get_study_results` gives the life
(cycles), the damage (percent; 100 is failure) and the load factor. Check:
read the S-N curve at the static stress amplitude (log-log between points);
zero based halves the amplitude.

## Motion of an assembly (Motion Analysis)

For a mechanism over time (a part falling or swinging, a motor turning a
wheel): on an assembly, fix what stays put and mate the rest (concentric and
coincident make a hinge). `create_motion_study` with a duration and gravity
(calling it again keeps the study's motors and gravity; another gravity needs
a new study name),
`add_motion_motor` on a free component (rotary on a cylindrical face, linear
on a flat face along its outward normal; `motion` constant, distance (then
holds) or oscillating; `relative_to` another component),
`add_motion_spring` between faces of two components (N/mm, free length),
`add_motion_force` on a flat face (N, along its outward normal),
`add_motion_torque` on a cylindrical face (N.m), `add_motion_damper` between
faces of two components (N.s/mm), then
`run_motion_study` and `get_motion_results` with the component names. It
gives each component's origin and summed rotation frame by frame (25 per
second). Check: a free part falls g t^2 / 2; a motor turns 6 x rpm degrees
per second; a distance motor ramps d (3x^2 - 2x^3) and holds; an oscillating
one swings amplitude (1 - cos 2 pi f t) / 2; a mass on a spring swings with period 2 pi sqrt(m / k); a free
mass under a force moves F t^2 / (2 m); a torque turns alpha t^2 / 2 with
alpha = T / I. Needs SOLIDWORKS Motion. No reaction forces.

After `run_motion_study`, use `trace_motion_point` with `component` and
`point_mm` in local mm to follow a gripper tip. Omit the point for the origin.
Give `reference_mm` in assembly mm to measure maximum sampled reach. Omit
`samples` for every frame or request 2 to 1000 evenly spaced times. Sparse
samples can miss a peak.

## Flow through a part (Flow Simulation)

For a pressure drop or the flow through a pipe, duct or manifold: close the
openings with lids (`add_flow_lids`, a point on each flat face around an
opening), save the part, then `create_flow_project`,
`add_flow_boundary` on the lids' inner faces (an inlet and one pressure
opening, e.g. environment_pressure 101325 Pa), `add_flow_goal` (static
pressure on each lid for the drop; volume_flow or mass_flow out), and
`run_flow_project`. Values are SI, pressures absolute, a flow leaving is
negative. Check: slow (laminar) flow in a round pipe drops
32 mu L V / D^2 (plus about 1.25 rho V^2 / 2 at the entrance).
`get_flow_field` then reads min/max over the fluid and values at points
(mm); the default mesh is coarse, so peaks read low. The fluid comes from
the template (water by default); another fluid needs a template saved from
the Flow Simulation wizard.
Heat: `add_flow_boundary` `temperature_k` for the fluid coming in,
`set_flow_heat_transfer` (conduction on, with a `solid_material` such as
Metals\Aluminum), `add_flow_heat_source` (W or W/m^2 on faces), then a
`temperature` goal with calculate bulk_average on the outlet. Check: the
rise is P / (m cp) (water cp about 4180 J/kg.K).
Flow around a part: `create_flow_project` with an external template (made
once in the Flow Simulation wizard and saved with Project > Create
Template; `template` is the name you saved it under), `set_flow_ambient` with the
free-stream `velocity_mps`, force goals (force_x for drag) on the part's
faces, `run_flow_project`. `set_flow_mesh` sets the global mesh level
(1-7, default 3). `export_flow_plot` writes a colour map of a quantity on
an xy, yz or xz plane to a PNG (blue low, red high, grey outside the
fluid); its reply gives the range.

## Assemblies: contacts, bolts and pins

`create_study`, `set_study_material`, `add_fixture`, `add_load`,
`run_study`, `get_study_results` and `list_studies` all work on an active
assembly. A face is `{"component": "<instance>", "point_mm": [x, y, z]}`,
the point in **that part's** coordinates, as `add_mate` takes it;
`list_faces` with `component` reports such points. `insert_component`
places a part's centre (bounding box) at the given point unless `anchor:
origin` is given.

- **Materials:** `set_study_material` with `component` sets one part; without
  it, every part.
- **Contacts:** touching components are bonded. `add_contact_set` with
  `faces_a` on one component and `faces_b` on another: `no_penetration`
  (they may separate and slide), `bonded` or `free`. Frequency and buckling
  studies solve every contact as bonded, so the tool refuses a
  no-penetration set on them.
- **Bolts:** `add_bolt_connector` with `head_edge` and `nut_edge`, a point
  on the rim of each hole where the head and nut sit, and
  `shank_diameter_mm` (optional `head_diameter_mm`, `preload_n` default 1 N,
  `material` default Alloy Steel). `preload_n` is an axial force, not a
  tightening torque. It refuses a bolt with no contact set
  between the two parts, and a zero preload: each would stop the solve on a
  SOLIDWORKS dialog.
- **Pins:** `add_pin_connector` with the two coaxial hole cylinders;
  `keyed: true` stops it turning, so it carries torque.
- **Results:** `connector_forces`, one entry per connector: `name`, `type`,
  `shear_n`, `axial_n` (positive in tension), `bending_n_m`, `torque_n_m`.
  `list_studies` adds `contact_set_count` and `connector_count`.

Checks: a bolt that holds a lapped plate against prying carries the load
times the lever ratio (live: 1996.7 N for 2000 N); a pin in single shear
carries the load, with bending = load x the offset to the shear plane (live:
1000.0 N, 10.009 N·m for 10 N·m); two bonded bars vibrate as one bar (live:
104.80 Hz for 104.77 Hz).

If a solve fails right after an earlier failed solve (a "Surface-to-surface
bond" message, or no results), run the study again: the same setup solves.

## Setup controls

- **Symmetry.** A half (or quarter) model: `add_fixture` with
  `fixture_type: "symmetry"` on each planar cut face, and the model's share
  of the load (half the force on a half model). Curved faces are refused.
  Live: a half cantilever matched the whole bar to 0.03 %.
- **Torque.** `add_load` with `load_type: "torque"`, `value` in N·m, on
  cylindrical faces of one axis. A reference axis is created through the
  first face (the reply's `axis.name`, `created: true`); `axis` names an
  existing one instead (required on an assembly). Positive turns
  right-handed about `axis.axis_direction`; `reverse` turns it the other
  way. `direction` and `per_length` are refused. On a whole cylinder the
  torque is spread along it: a shaft fixed at one end turns T L / (2 G J) at
  the other, and half the torque passes mid-length. To apply it at one
  place, put it on a short collar's cylinder.
- **Bearing loads** are not available. Put a force on the half of the hole
  the pin bears on (split the face with a split line first); the reaction is
  the same.
- **Listing and removing.** `list_study_setup` lists every fixture, load,
  contact set, connector and mesh control with SOLIDWORKS' name, kind and
  type. `remove_study_item` deletes one by that name (an unknown name lists
  the items and removes nothing). Replace = remove, then add. Results already
  solved are then stale (`results_stale`): `run_study` again.
- **Mesh controls.** `add_mesh_control` on `faces` or `edges` (points on the
  edges) with an `element_size_mm` below the study's global size and a
  `ratio` (1.1 to 3, default 1.5). Remesh with `mesh_study` before
  `run_study` on a study already meshed (`run_study` meshes only a study with
  no mesh, or one whose model has changed), giving it the same
  `element_size_mm` again if you gave one; `mesh_study` lists the
  `mesh_controls` used. Live: a 0.5 mm
  control on an 8 mm hole doubled the elements and moved the peak stress
  from 10 % low to 1.3 % of Kt x the net-section stress.
- **Values at points.** `probe_study_results` with up to 50 points (mm; on
  an assembly `{component, point_mm}` in that part's coordinates) gives the
  displacement and von Mises stress at each point's nearest node, with the
  node's position and `distance_mm`. Static studies only: for the others use
  `get_study_results`. A point must be on the model (within
  1 mm, or one element on a coarse mesh, of a node). Probe on a surface
  rather than inside a body, and away from fixtures and sharp corners.
  On an assembly `get_study_results` adds `component_stress`: each
  component's largest von Mises stress (with its node) and displacement.

## Limits

- Parts and assemblies; static, frequency, buckling, thermal and fatigue studies only (thermal: temperature, heat power, heat flux and convection, steady or transient on a part; fatigue: constant amplitude, library S-N curves only; no radiation; frequency needs a
  fixture: no free-free modes or soft springs; modes by count only); fixed, immovable, roller,
  hinge and symmetry fixtures; force, pressure, torque, remote force and
  gravity loads, uniform (no bearing loads). Beams: no joint picks or end
  releases; per-length loads measure straight members only. Assemblies:
  bonded, no-penetration and free contacts (no friction or shrink fit); bolt
  and pin connectors only (no springs, bearings or welds); no contact
  pressure. Adaptive: H-adaptive with default settings only. Mesh controls
  by element size and ratio only (no layers); no plots, reports or section
  clipping; results at points are von Mises and displacement only.
- Flow: no rotating regions, moving walls, fans or porous media (not in
  the API); parts and assemblies (faces by component on an assembly); the
  template's fluid and analysis type (no API to
  change them; make templates in the wizard);
  heat by surface sources only (no volume sources, wall coefficients or
  radiation); no volume goals; the only plot is a cut plane's colour map
  (`export_flow_plot`).
- Items are removed and added, not edited in place.
- `set_study_material` changes the part's material too (as SOLIDWORKS' Apply
  Material does); Simulation cannot report a study's own material name.
