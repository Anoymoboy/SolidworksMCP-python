# Proposal

## Why

The server can list a part's configurations but cannot change them, and it
has no equations at all. That blocks two common kinds of request:

- **Variants of one part.** "Make a long and a short version", "add a
  configuration with a 20 mm boss": the agent cannot create, switch or delete
  a configuration, and `set_dimension` changes a dimension in whatever
  configuration is active, with no way to keep a value to one configuration
  or apply it to all.
- **Driven sizes.** "Make the width a global variable and the hole sit at
  half of it", "keep the wall 2 mm whatever the size": the agent cannot add,
  edit or read equations or global variables, so a change to one size does
  not carry to the sizes that depend on it.

The SOLIDWORKS type library (2025, read 2026-12-04) has the calls:
- `IConfigurationManager.AddConfiguration2(Name, Comment, AlternateName,
  Options, ParentConfigName, Description, Rebuild)` and
  `ActiveConfiguration`; `IModelDoc2.ShowConfiguration2(name)` and
  `DeleteConfiguration2(name)`;
- `IDimension.SetSystemValue3(value, WhichConfigurations, ConfigNames)` and
  `GetSystemValue3(WhichConfigurations, ConfigNames)`
  (`swInConfigurationOpts_e`: 1 this configuration, 2 all, 3 the ones
  named);
- `IModelDoc2.GetEquationMgr()` and `IEquationMgr`: `GetCount`,
  `Equation(i)`, `Value(i)`, `GlobalVariable(i)`, `Add3(index, equation,
  solve, WhichConfigurations, ConfigNames)`,
  `SetEquationAndConfigurationOption`, `Delete(i)`, `EvaluateAll` and
  `Status`.

## What Changes

Seven new tools (250 → 257) and a configuration option on two existing ones:

- **`add_configuration`**: a new configuration of the active part, a copy of
  the active one (or of `copy_from`), optionally made active; the reply
  lists every configuration and the active one.
- **`activate_configuration`**: show a configuration by name.
- **`delete_configuration`**: delete one that is not active (the last one is
  refused).
- **`set_dimension`** gains `configurations` (`this`, the default and
  today's behaviour; `all`; or a list of names) and **`get_dimension`**
  gains `configuration` (read the value in a named configuration without
  switching to it).
- **`list_equations`** (read-only): every global variable and equation with
  its index, text, evaluated value and whether it is a global variable.
- **`add_equation`**: a global variable (`"Width" = 40`) or an equation
  (`"D1@Sketch1" = "Width" / 2`), for all configurations (the probe found
  the per-configuration calls refuse every form under late binding); the
  model is rebuilt and the evaluated value read back.
- **`edit_equation`** and **`delete_equation`**: by index or by the name on
  its left-hand side.

Each tool reads its result back (the configuration list, the dimension's
value, the equation's evaluated value) rather than trusting the call.

Not in this change: design tables (`manage_design_table` stays planned),
configuration-specific suppression of features, configuration properties
(BOM options, alternate names), linked equation files, and equations in
assemblies or drawings.

No breaking changes: `set_dimension` and `get_dimension` behave as today
when the new fields are left out.

## Capabilities

### New Capabilities
- `tools/configurations-equations`: creating, switching and deleting
  configurations, dimension values per configuration, and global variables
  and equations.

### Modified Capabilities
- `agents/usage-skill`: the cross-tool requirement adds configurations and
  equations to the build workflow.

## Impact

- **Touches COM/adapter code.** New adapter methods on the base interface,
  the circuit-breaker and connection-pool wrappers, the mock adapter and a
  new mixin (`adapters/solidworks/configurations.py`); `get_dimension` and
  `set_dimension` gain an optional argument on every layer. All COM calls
  stay on the connect thread through `_handle_com_operation`.
- Tools: a new `tools/configurations.py` with the seven tools;
  `modeling.py`'s dimension inputs gain the new fields; `tool_hints.py`,
  `support_levels.py`, `error_classifier.py`.
- Docs: a new catalog page, tool counts, API coverage (configuration and
  equation rows), the pitfalls catalogue and the usage skill.
- Tests: unit tests on the mock and fake COM objects at 100 % coverage, and
  live tests that read every value back after a rebuild and check volumes.
