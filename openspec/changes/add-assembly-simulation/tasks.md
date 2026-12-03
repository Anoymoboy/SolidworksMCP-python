# Tasks

Built in phases like `add-frequency-buckling-studies`. Each phase follows
the same steps:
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

## 1. Probe the open calls (no tools yet)

- [x] 1.1 Probe, `spikes/simulation/probe_assembly_simulation.py`, on
  assemblies built with the existing part and assembly tools (parts saved
  to a temp folder, inserted and mated):
  - a study on an assembly; faces from `component_faces` passed to
    `AddRestraint` and `AddForce3` (and, if refused, the selection route);
  - `GetGlobalContact` and `SetGlobalContact` read and set;
    `CreateContactSet` with each candidate type on two touching plates;
  - the steel and aluminium bar: per-component materials and the series
    displacement against F (L₁/(E₁A) + L₂/(E₂A));
  - the bolted lap joint: `AddBoltConnector` inputs, `BoltConnectorEndEdit`
    codes, `GetConnectorForces2`'s array against the 1000 N load;
  - the keyed pin joint: `AddPinConnector`, the key option, its forces;
  - a frequency and a buckling study on the bonded bar, and with a
    no-penetration contact set.

  Verify: findings in `design.md` (open questions 1-5) and
  `docs/agents/com-api-pitfalls.md`; the spec amended where a finding
  changes it, before group 2.

  Found (2026-12-03, one case per process; see `design.md`): component
  faces work for fixtures, loads, contact sets and pins; bolts take hole
  rim edges; per-component material and reactions work; the steel and
  aluminium bar -0.24 %, the bolt's prying force -0.16 %, the pin's shear
  exact, the bonded bars' frequency +0.03 %. Plan changes: no global
  contact tool (it does not change the solve); bolts need a preload and a
  contact set (else dialogs); non-bonded sets refused on frequency and
  buckling studies.

## 2. Phase A: studies on assemblies

- [x] 2.1 Pure helpers in `adapters/solidworks/simulation_assembly.py`:
  face-item validation (component and point on an assembly), the
  part-or-assembly gate, and messages. Verify: unit tests at 100 %.
- [x] 2.2 `base.py`: `component` on `set_study_material` and `list_faces`,
  documented. Pass-throughs in `circuit_breaker.py` and
  `connection_pool.py`. Verify: base and wrapper tests.
- [x] 2.2m Mock adapter: assembly studies, component faces on a canned
  block per component, `component` on `set_study_material` and
  `list_faces`, the same validation and errors. Verify: mock tests.
- [x] 2.3 Real adapter: the gate on every simulation method (part-only kept
  for `set_study_beams` and `create_solid_copy`); assembly faces in
  `resolve_faces`; per-component materials; `list_faces` with `component`.
  Verify: fake-COM unit tests.
- [x] 2.4 Tools: the face-item shape in every simulation tool that takes
  faces, `component` on `set_study_material` and `list_faces`, messages,
  hints and classifier rules. Verify: tool and classifier tests.
- [x] 2.5 Live tests: the steel and aluminium bar against the series
  formula; `list_faces` on a component; the error cases. Verify: passing
  live, then the user's demo sign-off.

## 3. Phase B: contacts

- [x] 3.1 Pure helpers: contact types (input codes 0 no penetration, 1
  bonded, 2 free; read back 0, 1, 3), input checks, payloads. Verify: unit
  tests at 100 %.
- [x] 3.2 `base.py` and wrappers: `add_contact_set`. Verify: base and
  wrapper tests.
- [x] 3.2m Mock adapter: contact sets per study, the same errors;
  `list_studies` with `contact_set_count`. Verify: mock tests.
- [x] 3.3 Real adapter: `add_contact_set`, the frequency and buckling rule,
  and the listing. Verify: fake-COM unit tests.
- [x] 3.4 Tools: `add_contact_set`, support levels, hints, classifier rules,
  tool counts. Verify: tool tests.
- [x] 3.5 Live tests: two steel cantilevers side by side, the upper one
  pressed onto the lower: no contact set (bonded, one deep beam), a
  no-penetration set (the bars share the load: F L^3 / (8 E (2 I)), 3 %)
  and a free set (the upper bar alone: F L^3 / (8 E I), 3 %);
  `list_studies` counts; a refused same-component set; a refused
  non-bonded set on a frequency study. (A pin case moves to phase C.)
  Verify: passing live, then the user's demo sign-off.

## 4. Phase C: connectors

- [x] 4.1 Pure helpers: bolt and pin inputs (positive preload), error-name
  maps, the `connector_forces` payload (16 values per location: shear x, y,
  z, resultant; axial x, y, z, signed; bending x, y, z, resultant; torque
  x, y, z, signed). Verify: unit tests at 100 %.
- [x] 4.2 `base.py` and wrappers: `add_bolt_connector`,
  `add_pin_connector`. Verify: base and wrapper tests.
- [x] 4.2m Mock adapter: connectors per study and deterministic
  `connector_forces` (D8). Verify: mock tests, including the spec's mock
  scenario.
- [x] 4.3 Real adapter: both methods (the bolt's rim edges found from the
  hole face at the point; the contact-set check between the bolted
  components) and the connector-force reader in `get_study_results`. Verify: fake-COM unit tests.
- [x] 4.4 Tools: both tools, the results message, support levels, hints,
  classifier rules, tool counts. Verify: tool tests.
- [ ] 4.5 Live tests: the bolted lap joint (prying force 2000 N, 1 %; the
  reaction 0.5 %), the keyed pin joint (shear 1000 N and bending 10 N·m,
  1 %), a bolt refused without a contact set; the bonded bars' frequency
  (104.8 Hz, 3 %). Verify: passing live, then the user's
  demo sign-off.

## 5. Phase D: docs and close-out

- [ ] 5.1 Docs: the simulation catalog page (assemblies, contacts,
  connectors, examples, limits), tool counts, API coverage 2.19, pitfalls,
  `SKILL.md` and its simulation reference. Verify: `mkdocs build --strict`,
  the tool-count check and the skill tests.
- [ ] 5.2 Commit the useful probe and delete throwaway spikes. Archive the
  change and sync the specs. Verify:
  `openspec/specs/tools/assembly-simulation/spec.md` exists, and the
  static, face-inspection and usage-skill specs carry the changes.
