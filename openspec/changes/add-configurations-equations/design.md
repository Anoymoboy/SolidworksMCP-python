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
`SolidWorksConfigurationsMixin`), `adapters/solidworks/equations.py` (the
same for `SolidWorksEquationsMixin`, kept apart to keep each module small)
and `tools/configurations.py` (the seven tools), registered beside the file-management tools, which own
`list_configurations`. `get_dimension` / `set_dimension` stay where they are
(`io.py`, `modeling.py`); when the new argument is given the tools call two
new adapter methods, `get_dimension_in_configuration` and
`set_dimension_in_configurations` (every layer), so the existing adapter
methods and their default path are untouched.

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
configuration by activating it and reading `SystemValue`, then returns to
the configuration that was active (`GetSystemValue3` reads 0.0 for a
configuration that needs a rebuild). `get_dimension` with `configuration`
reads the same way. Names are checked against the list first, since
`SetSystemValue3` returns 0 for an unknown one. A non-zero return
(`swSetValueReturnStatus_e`) is an error naming the status (a driven
dimension, for one). Without `configurations` the existing code runs.

### D4. Equations

`list_equations` walks `GetCount` / `Equation(i)` / `Value(i)` /
`GlobalVariable(i)`; the name is the quoted left-hand side. `add_equation`
appends with `Add2(-1, text, True)` (for all configurations: `Add3` fails
under late binding), rebuilds, and reads the new entry back; -1 is an error
and leaves nothing. `edit_equation` puts the indexed `Equation` property,
rebuilds and reads the text back; an unchanged text is an error.
`delete_equation` uses `Delete(i)`; a global variable other equations use
is refused first (naming them), and so is a second equation for a name that
has one. Names resolve to an index by the listing (exact, then ignoring
case). Values are in model units (mm for lengths), as
`Value` returns them.

### D5. The mock

The mock keeps per-part configurations (a list, the active one, and for
each a dict of dimension values that falls back to the part's), and an
equation list. It evaluates equations with numbers, quoted names and
`+ - * /` (no functions) and applies an equation whose left-hand side is a
dimension name to that dimension, so tests check the same shapes and errors.

## Risks / Trade-offs

- **Equations for all configurations only.** The per-configuration calls
  refuse under late binding; a value that differs by configuration is set
  with `set_dimension` and `configurations` instead.
- **A failed equation left behind.** The probe found `Add2` adds nothing
  when it refuses; the tool still compares the count before and after and
  deletes any extra entry, so the model is unchanged.
- **Rebuild errors.** A value that breaks a feature (a cut deeper than the
  part) rebuilds with errors; the tool reports `rebuild_model`'s errors
  rather than leaving them silent.
- **Configuration-specific edits by default.** SOLIDWORKS' own default for
  a new value is "this configuration"; the tool keeps that default and says
  in its description that `all` changes every configuration.

## Migration Plan

Additive: existing calls behave as today. Rollback is reverting the change.

## Probe Findings (task 1.1, 2026-12-04)

Settled live on SOLIDWORKS 2025 with a 60 x 40 x 10 mm block (pitfall #59):
1. `AddConfiguration2(name, "", "", 0, "", "", True)` copies the active
   configuration (volume unchanged) and activates it; option 128 adds
   without activating. To copy another configuration, show it first (D2
   stands).
2. `DeleteConfiguration2` returns False and deletes nothing for the active
   configuration, the last one and an unknown name; True otherwise.
   `ShowConfiguration2` returns False for an unknown name. The tools still
   check names and the active one first, for a clear message.
3. `SetSystemValue3` with 1 / 2 / 3 applies as asked (volumes 48 000,
   36 000, 72 000 mm3 match by hand) and returns 0, also for an unknown
   name, so names are checked first. `GetSystemValue3(3, [name])` returns
   0.0 for a configuration that needs a rebuild, so it is not used: **D3
   amended**, a value in another configuration is read by activating it,
   reading `SystemValue` and returning to the configuration that was active.
4. `GetEquationMgr` works once flagged; `Value(i)` is in model units.
   `Add3` and `SetEquationAndConfigurationOption` return -1 with every
   `ConfigNames` form, so **D4 amended**: `Add2(-1, text, True)` appends (it
   returns the index, or -1 and adds nothing for an unknown name, bad
   syntax or a loop); an edit puts the indexed `Equation` property and
   reads the text back (a bad text is dropped silently); `Delete(i)`
   returns -1 for a bad index. `EvaluateAll` and `Status` are not checks;
   `EditRebuild3` alone makes the dimensions follow. Equations apply to all
   configurations; `add_equation` loses its `configurations` field.
