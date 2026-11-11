# Simulation (linear static studies)

The simulation tools drive SOLIDWORKS Simulation on the active part. They
need a licence that includes Simulation; `create_study` loads the add-in
(a few seconds the first time). If a tool answers
`error_type: simulation_unavailable`, tell the user to enable SOLIDWORKS
Simulation under Tools > Add-ins.

## Units

| Quantity | Unit |
| --- | --- |
| Force (`add_load`, `load_type: force`) | N, the **total** over all the faces |
| Pressure (`add_load`, `load_type: pressure`) | MPa (= N/mm2), on each face |
| Remote load (`add_remote_load`) | `force_n` in N, `location_mm` in mm, global axes |
| Element size, displacement | mm |
| Stress, elastic modulus, yield strength | MPa |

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
   `set_material` does not reach it.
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
9. `get_study_results`: `displacement_mm.max_resultant.value` (mm),
   `von_mises_mpa.max.value` (MPa, nodal), `factor_of_safety.min`;
   `reaction_force_n` (summed reactions) and `mesh` (final node and element
   counts, after any adaptive loops).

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

## Limits

- Parts only; static studies only; fixed, immovable, roller and hinge
  fixtures (no symmetry); force, pressure and remote force loads, uniform.
  Adaptive: H-adaptive with default settings only. No mesh controls, plots
  or reports.
- A study's fixtures and loads cannot be edited or removed by these tools; to
  change a setup, create a new study.
- `set_study_material` changes the part's material too (as SOLIDWORKS' Apply
  Material does); Simulation cannot report a study's own material name.
