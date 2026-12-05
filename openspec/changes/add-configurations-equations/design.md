# Design

## Context

`list_configurations` (`io.py`) reads `IModelDoc2.GetConfigurationNames`;
its support level is unchecked. `get_dimension` / `set_dimension` (`io.py`)
use `IModelDoc2.Parameter(name)` and the dimension's `SystemValue`, which
reads and writes the active configuration only, then rebuild with
`EditRebuild3`. `list_model_dimensions` lists dimensions by full name.
`manage_design_table` is a planned tool (no adapter implements it). There is
no equation code.

The type library gives the calls in the proposal. What it does not say, and
the probe must settle:
- whether `AddConfiguration2` copies the active configuration's dimension
  values, whether it activates the new configuration (and what
  `swConfigOption_DontActivate` = 128 does), and what `ParentConfigName`
  does (a derived configuration, not a copy, which is not wanted here);
- how to copy a configuration that is not active (activate it, add, then
  return);
- `DeleteConfiguration2` on the active configuration and on the last one;
- `SetSystemValue3` with 1 / 2 / 3 and a `VARIANT` array of names (and what
  it returns: `swSetValueReturnStatus_e`), and whether `GetSystemValue3(3,
  [name])` reads a configuration that is not active (it returns an array,
  one value per name);
- `GetEquationMgr` under late binding (flagging), the units `Value(i)`
  returns (model units or metres), `Add3`'s index (-1 to append?),
  `Status` after a bad equation, whether a failed `Add3` leaves a broken
  entry that must be deleted, and whether `EvaluateAll` plus a rebuild is
  needed for dimensions to follow.

## Goals / Non-Goals

**Goals:**
- Configurations created, switched and deleted by name, with the list and
  the active one read back each time.
- A dimension set in this, all or named configurations, and read in any
  configuration without switching.
- Global variables and equations listed, added, edited and deleted, with
  evaluated values read back.
- Each checked live by reading back after a rebuild, and by volume where a
  size changes.

**Non-Goals:**
- Design tables, configuration-specific feature suppression, configuration
  properties (BOM, alternate names, parent-child), linked equation files,
  equations in assemblies and drawings.

## Decisions

### D1. One module, one mixin, one tool module

`adapters/solidworks/configurations.py` (pure helpers, then
`SolidWorksConfigurationsMixin`) and `tools/configurations.py` (the seven
tools), registered beside the file-management tools, which own
`list_configurations`. `get_dimension` / `set_dimension` stay where they are
(`io.py`, `modeling.py`) and call a helper from the new module when the new
argument is given, so their default path is untouched.

### D2. Copying a configuration

`add_configuration` activates `copy_from` (if it is not active), calls
`AddConfiguration2(name, "", "", options, "", description, True)` with no
parent (a plain copy), then activates the new configuration or returns to
the one that was active, as `activate` says. The reply reads back the list
and the active name.

### D3. Configuration scope for dimensions

`set_dimension` with `configurations` maps `this` → 1, `all` → 2, a list →
3 with the names as a `VARIANT` array, calls `SetSystemValue3(value_m,
which, names)`, rebuilds, and reads the value back in each target
configuration with `GetSystemValue3(3, [name])`. A non-zero return
(`swSetValueReturnStatus_e`) is an error naming the status (a driven
dimension, for one). Without `configurations` the existing code runs.

### D4. Equations

`list_equations` walks `GetCount` / `Equation(i)` / `Value(i)` /
`GlobalVariable(i)`; the name is the quoted left-hand side. `add_equation`
appends with `Add3(-1 or count, text, True, which, names)`, then
`EvaluateAll` and a rebuild, then reads `Status` and the new entry; a
failure deletes whatever the call left and is an error. `edit_equation`
uses `SetEquationAndConfigurationOption`; `delete_equation` uses
`Delete(i)`. Names resolve to an index by the listing (exact, then ignoring
case). Values are reported in model units (mm for lengths) once the probe
settles which unit `Value` returns.

### D5. The mock

The mock keeps per-part configurations (a list, the active one, and for
each a dict of dimension values that falls back to the part's), and an
equation list. It evaluates equations with numbers, quoted names and
`+ - * /` (no functions) and applies an equation whose left-hand side is a
dimension name to that dimension, so tests check the same shapes and errors.

## Risks / Trade-offs

- **Unknown units.** `IEquationMgr.Value` may return metres or model units;
  the probe decides, and the tool says which.
- **A failed equation left behind.** If `Add3` leaves an entry that does not
  evaluate, the tool deletes it, so the model is unchanged.
- **Rebuild errors.** A value that breaks a feature (a cut deeper than the
  part) rebuilds with errors; the tool reports `rebuild_model`'s errors
  rather than leaving them silent.
- **Configuration-specific edits by default.** SOLIDWORKS' own default for
  a new value is "this configuration"; the tool keeps that default and says
  in its description that `all` changes every configuration.

## Migration Plan

Additive: existing calls behave as today. Rollback is reverting the change.

## Open Questions

To be settled by the probe (task 1.1), one case per process:
1. `AddConfiguration2`: copy, activation, options; copying a configuration
   that is not active.
2. `DeleteConfiguration2` on the active and the last configuration.
3. `SetSystemValue3` / `GetSystemValue3` with scopes and names; return
   codes.
4. `IEquationMgr` access, `Value` units, `Add3` index and failure,
   `EvaluateAll` and rebuild, `Status` codes.
