# Design

## Probe Findings

Measured on SOLIDWORKS 2025, 2026-12-07
(`spikes/assembly/probe_explode_configurations.py`): two 40 x 30 x 20 mm
blocks in an assembly.

- `GetExplodedViewNames2(config)` lists one configuration's views
  (`None` when it has none); `GetExplodedViewConfigurationName(view)` names
  a view's configuration. A new configuration starts with no views.
- `CreateExplodedView()` adds "Exploded View<n>" (numbered across the
  assembly) to the active configuration and makes it current, with an
  automatic "Chain1" step, deleted as before.
- The active configuration's `GetNumberOfExplodeSteps` / `GetExplodeStep`
  read the current view's steps, and `AddExplodeStep2` adds to it.
  `ShowExploded2(True, name)` switches the current view: View1's 30 mm x
  step and View2's 20 mm y step each came back with their positions.
- `ShowExploded2` with a view of another configuration returns False and
  does nothing; after `ShowConfiguration2` it works.
  `ShowExploded2(False, name)` collapses only the current view (False for
  another).
- Exploded views are not features: `FeatureByName("Exploded View1")` is
  None, and nothing reads which view is current.
- `IConfigurationManager.AddConfiguration2` works on an assembly as on a
  part.

## Decisions

### D1. The current view is tracked

Nothing reads the current view, so the adapter remembers the view it last
made or showed per document and configuration. With none remembered, the
only view of the configuration is current; with several and none
remembered, `view` is None and `views` lists them.

### D2. Showing another configuration's view switches configuration

`set_exploded(view=...)` looks up the view's configuration and activates it
first, reporting `configuration`. Collapsing tries the current view, then
each of the configuration's views, until `IsExploded` reads False.

### D3. Configurations of assemblies

The three configuration tools accept a part or an assembly; dimensions per
configuration, design tables and equations stay part-only.
