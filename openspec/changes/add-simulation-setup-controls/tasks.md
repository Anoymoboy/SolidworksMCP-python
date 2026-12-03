# Tasks

Built in phases like `add-assembly-simulation`. Each phase follows the same
steps:
1. Probe live.
2. Build the adapter and wire every layer.
3. Write unit tests at 100 % coverage, with no pragmas.
4. Run the live tests.
5. Get the user's approval through live demos.
6. Push, open a PR, wait for CI, merge.

Probes run in process through `PyWin32Adapter._sim`, one case per process.
Never delete a study with fixtures; close the scratch documents without
saving. Never select a simulation element. Never switch git branches while a
live test runs. A solve that shows a modal box or makes no progress for a
few minutes: stop, and ask the user to answer or cancel it in SOLIDWORKS.
After a failed solve, run the study again before drawing conclusions
(pitfall #56).

## 1. Probe the open calls (no tools yet)

- [ ] 1.1 Probe, `spikes/simulation/probe_setup_controls.py`, on parts built
  with the existing tools:
  - `shaft`: a 20 mm, 200 mm steel shaft, fixed at one end, a 100 N·m
    torque through `AddForce3` (type 2) with the cylinder face and with a
    reference axis as `RefGeom`; twist and surface stress against
    T L / (G J) and sqrt(3) x 16 T / (pi d^3);
  - `half`: a 20 x 20 x 200 cantilever and its lengthwise half with a
    symmetric restraint (type 2) on the cut face; tip displacements;
  - `lug`: a lug with a hole, `AddBearingLoad` with `Nothing`, a reference
    plane and a coordinate-system feature as the system; the direction
    mapping; `BearingLoadEndEdit` codes; the reaction;
  - `setup`: a study with a fixture, a force, a torque, a symmetry
    fixture and a mesh control; `GetLoadsAndRestraints` `Type`, `Name`,
    `EntityCount`, `State`; `DeleteLoadsAndRestraints` on each (and on a
    bolt in a small assembly), `DeleteMeshControl`;
  - `mesh`: the plate with a hole: `ApplyMeshControl`, the edit pair,
    `ElementSize` / `Ratio` / `Units` read-back, element counts and the
    peak stress against Kt;
  - `probe`: the axial bar: `GetDisplacementAtPoints`,
    `GetDisplacementForEntities`, `GetStressForEntities2` by node on a
    face and a body, `GetNodeDataFromEntity`, `GetNodeLocation`; on the
    steel and aluminium bars, a component as the entity.

  Verify: findings in `design.md` (open questions 1-5) and
  `docs/agents/com-api-pitfalls.md`; the spec amended where a finding
  changes it, before group 2.

## 2. Phase A: symmetry, torque and bearing loads

- [ ] 2.1 Pure helpers in `adapters/solidworks/simulation_setup.py`:
  symmetry and torque validation (planar faces; cylindrical and coaxial
  faces, or `axis`), the bearing-load inputs (direction across the axis,
  distribution), messages. Verify: unit tests at 100 %.
- [ ] 2.2 `base.py`: `symmetry` in `add_fixture`, `torque` and `axis` in
  `add_load`, the new `add_bearing_load`, documented. Pass-throughs in
  `circuit_breaker.py` and `connection_pool.py`. Verify: base and wrapper
  tests.
- [ ] 2.2m Mock adapter: the same values, validation and errors; bearing
  load in the reaction. Verify: mock tests.
- [ ] 2.3 Real adapter: symmetry and torque in `add_fixture` / `add_load`,
  `add_bearing_load` (with the coordinate system the probe settled), and
  every add tool's `name` read back from SOLIDWORKS. Verify: fake-COM unit
  tests.
- [ ] 2.4 Tools: the new values and `add_bearing_load`, support levels,
  hints, classifier rules, tool counts. Verify: tool tests.
- [ ] 2.5 Live tests (`tests/live/test_live_sw_setup_controls.py`): the
  half model against the whole (2 %), the shaft's twist and surface stress
  (5 %), the lug's reaction (0.5 %), a symmetry fixture refused on a
  cylinder. Verify: passing live, then the user's demo sign-off.

## 3. Phase B: listing and removing study items

- [ ] 3.1 Helpers: the `Type` code table (kind and type), name lookup and
  the unknown-name message. Verify: unit tests at 100 %.
- [ ] 3.2 Every layer: `list_study_setup` and `remove_study_item` (base,
  wrappers, mock with named items). Verify: base, wrapper and mock tests,
  including the spec's mock scenario.
- [ ] 3.3 Real adapter: the listing over loads, restraints, connectors,
  contact sets and mesh controls; removal by kind, read back. Verify:
  fake-COM unit tests.
- [ ] 3.4 Tools: both tools, the stale-results flag, support levels, hints,
  classifier rules, tool counts. Verify: tool tests.
- [ ] 3.5 Live tests: replace a load (reaction 1000 N, 0.5 %), the listing
  after a full setup, an unknown name refused. Verify: passing live, then
  the user's demo sign-off.

## 4. Phase C: mesh controls

- [ ] 4.1 Helpers: size and ratio validation against the default size,
  messages. Verify: unit tests at 100 %.
- [ ] 4.2 Every layer: `add_mesh_control`, and the controls in the
  `mesh_study` reply. Verify: base, wrapper and mock tests.
- [ ] 4.3 Real adapter: faces or edges, `ApplyMeshControl`, the edit pair,
  read-back; `mesh_study` lists the controls. Verify: fake-COM unit tests.
- [ ] 4.4 Tools: the tool, support level, hints, classifier rules, tool
  counts. Verify: tool tests.
- [ ] 4.5 Live tests: the plate with a hole (more elements; the peak
  stress within 5 % of Kt x the net-section stress), a size larger than the
  default refused. Verify: passing live, then the user's demo sign-off.

## 5. Phase D: results at points and per component

- [ ] 5.1 Helpers: point validation, nearest-node selection, the result
  shapes. Verify: unit tests at 100 %.
- [ ] 5.2 Every layer: `probe_study_results`; `component_stress` in
  `get_study_results` on an assembly (mock: the axial estimate and a
  per-component split). Verify: base, wrapper and mock tests.
- [ ] 5.3 Real adapter: nodes near each point, displacement and von Mises
  at them; the per-component maxima. Verify: fake-COM unit tests.
- [ ] 5.4 Tools: the tool and the results field, support level, hints,
  classifier rules, tool counts. Verify: tool tests.
- [ ] 5.5 Live tests: the axial bar probed at x = 50 and 100 (3 %), the
  shaft's surface stress probed at mid-length (5 %), the steel and
  aluminium bars' `component_stress`, a point off the model refused.
  Verify: passing live, then the user's demo sign-off.

## 6. Phase E: docs and close-out

- [ ] 6.1 Docs: the simulation catalog page (the new values and tools,
  examples, limits), tool counts, API coverage 2.19, pitfalls, `SKILL.md`
  and its simulation reference. Verify: `mkdocs build --strict`, the
  tool-count check and the skill tests.
- [ ] 6.2 Commit the useful probe and delete throwaway spikes. Archive the
  change and sync the specs. Verify:
  `openspec/specs/tools/simulation-setup-controls/spec.md` exists, and the
  usage-skill spec carries the change.
