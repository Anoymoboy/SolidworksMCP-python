# Design

## Context

`io.py` reads component placements (`_component_transforms`, from
`IComponent2.Transform2`), which follow the exploded display. Mates
(`mates.py`) are read from the feature tree.

## Probe Findings

Measured on SOLIDWORKS 2025, 2026-12-05 (`spikes/assembly/probe_explode.py`),
two 40 x 30 x 20 mm blocks, the second free:

1. **`AddExplodeStep2` needs an exploded view** (error 2 without one).
   `IAssemblyDoc.CreateExplodedView()` makes "Exploded View1" but also adds
   an automatic step "Chain1" that moves a block ~29 mm in z; deleting it
   (`IConfiguration.DeleteExplodeStep("Chain1")`) puts the block back.
2. **Selections:** the components under mark 1 and a direction entity (an
   assembly plane) under mark 2, appended. With mark 0 for both the call
   fails (error 3).
3. **Direction:** `ExplDirIndex` picks an axis of the selected entity; 2 is
   a plane's normal. Right Plane, index 2: +x; Top Plane: +y; Front Plane:
   +z (`ReverseDir` true: -z). Measured: 30 mm along x, 20 along y and 40
   against z moved the block exactly so.
4. **Read back:** `GetNumberOfExplodeSteps`, `GetExplodeStep(i)`
   (`IExplodeStep`: `Name` "Explode Step1"..., `GetComponentName(j)`,
   `ExplodeDistance` in m, `GetComponentXform()` whose translation is the
   step's move in m). Component `Transform2` follows the exploded view.
5. **Show:** `ShowExploded2(show, "Exploded View1")` returns True and
   `IsExploded` follows; with an empty view name it returns False.
6. **Delete:** `DeleteExplodeStep(name)` returns True and the block moves
   back by that step.

## Goals / Non-Goals

**Goals:** steps along the assembly axes, read back by the components'
positions; steps listed and deleted; the view exploded and collapsed.
**Non-Goals:** rotations, radial steps, edge directions, sub-assemblies.

## Decisions

### D1. Where the code goes

A new `exploded_views.py` mixin (pure helpers: axis to plane and reverse,
step read-back, messages; the COM side). Tools join `tools/modeling.py`
beside the mate tools.

### D2. Inputs

`add_explode_step`: `components` (instance names), `axis` (`x`, `y`, `z`,
`-x`, `-y`, `-z`), `distance_mm` (positive). `delete_explode_step`:
`name`. `set_exploded`: `exploded` (true or false). `list_explode_steps`:
none.

### D3. The reply

`steps` (each `name`, `components`, `distance_mm`, `move_mm` from the step
transform), `exploded`, and for `add_explode_step` the `moved` components
with how far each moved (from `Transform2` before and after). A step that
does not move its components by the distance is deleted and reported.

### D4. The exploded view

Made on the first step: `CreateExplodedView`, then its automatic steps
(present right after creation) deleted, so only the steps asked for exist.

### D5. The mock

The mock keeps steps per assembly and an exploded flag, with the same names
and errors.

## Risks / Trade-offs

- The plane names are SOLIDWORKS' English defaults (Right, Top, Front
  Plane); a template with renamed planes is reported.

## Migration Plan

None: new tools only.
