# Tasks

Built in phases like `add-part-features`. Each phase follows the same steps:
1. Probe live.
2. Build the adapter and wire every layer.
3. Write unit tests at 100 % coverage, with no pragmas.
4. Run the live tests.
5. Get the user's approval through live demos.
6. Push, open a PR, wait for CI, merge.

Probes run in process through the adapter, one case per process, on scratch
parts closed without saving. Never switch git branches while a live test
runs. A call that hangs or a modal box: stop and ask the user to read it
out. A build that never returns, followed by `NewDocument` failing, means
SOLIDWORKS needs a restart.

## 1. Probe the calls (no tools yet)

- [x] 1.1 Probe, `spikes/configurations/probe_configurations.py`, on a
  10 mm extruded block built with the existing tools:
  - `configs`: `AddConfiguration2` (copy, activation, option 128), the
    list and `ActiveConfiguration` after; copying a configuration that is
    not active; `ShowConfiguration2`; `DeleteConfiguration2` on the active,
    another and the last configuration;
  - `dims`: `SetSystemValue3` on the extrusion depth with 1, 2 and 3 (one
    name), its return codes; `GetSystemValue3(3, [name])` for an inactive
    configuration; the volume in each configuration;
  - `equations`: `GetEquationMgr`, a global variable and an equation that
    drives the sketch width, `Value` units, `Add3` with index -1 and with
    the count, `EvaluateAll`, rebuild, `Status`; an equation with an
    unknown name (what is left behind); `SetEquationAndConfigurationOption`;
    `Delete`; an equation for one configuration only.

  Verify: findings in `design.md` (open questions 1-4) and
  `docs/agents/com-api-pitfalls.md`; the spec amended where a finding
  changes it, before group 2.

## 2. Phase A: configurations and dimensions per configuration

- [x] 2.1 Pure helpers in `adapters/solidworks/configurations.py`: name
  validation, the scope mapping, messages. Verify: unit tests at 100 %.
- [x] 2.2 Every layer: `add_configuration`, `activate_configuration`,
  `delete_configuration`, the `get_dimension` / `set_dimension` arguments
  (base, wrappers, mock with per-configuration values). Verify: base,
  wrapper and mock tests.
- [x] 2.3 Real adapter: the calls, read-back of the list, the active name
  and the values. Verify: fake-COM unit tests.
- [x] 2.4 Tools in `tools/configurations.py` and the dimension inputs:
  support levels (and `list_configurations` checked live), hints,
  classifier rules, tool counts. Verify: tool tests.
- [x] 2.5 Live tests (`tests/live/test_live_sw_configurations.py`): the
  long variant (20 mm in `Long`, 10 mm in `Default`, volumes 0.1 %), a
  value for all, deleting the active configuration refused. Verify:
  passing live, then the user's sign-off.

## 3. Phase B: global variables and equations

- [x] 3.1 Helpers: equation text and name parsing, the mock evaluator,
  messages. Verify: unit tests at 100 %.
- [x] 3.2 Every layer and the real adapter: `list_equations`,
  `add_equation`, `edit_equation`, `delete_equation`. Verify: base,
  wrapper, mock and fake-COM tests.
- [x] 3.3 Tools, support levels, hints, classifier rules, tool counts.
  Verify: tool tests.
- [x] 3.4 Live tests (`tests/live/test_live_sw_equations.py`): the depth
  driven by a global variable (edited, volume 0.1 %), a bad equation refused
  with the list unchanged, the driver deleted. Verify: passing live, then the user's sign-off.

## 4. Phase C: docs and close-out

- [x] 4.1 Docs: a catalog page, tool counts, API coverage (configuration
  and equation rows), pitfalls, `SKILL.md` and its references. Verify:
  `mkdocs build --strict`, the tool-count check and the skill tests.
- [x] 4.2 Commit the probe; archive the change and sync the specs. Verify:
  `openspec/specs/tools/configurations-equations/spec.md` exists, and the
  usage-skill spec carries the change.
