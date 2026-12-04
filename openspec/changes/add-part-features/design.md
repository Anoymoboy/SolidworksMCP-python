# Design

## Context

Solid features live in `adapters/solidworks/features.py` (3 500 lines:
extrude, revolve, cut, fillet, chamfer, mirror, circular pattern, reference
geometry) with tools in `tools/modeling.py` (2 400 lines). The extrude,
revolve and cut tools add a `measured_change` block (volume, bounding box
and body counts before and after, best effort; spec
`tools/measured-feature-change`). Selection goes through `FaceEdgeSelector`
(`face_at_point`, `faces`, edges near a point) and `SelectByID2` with a
`VT_DISPATCH` null callout (pitfall #1). Patterns and mirrors are `_beta`:
patterning a cut is reported as an error (`support_levels.py`).

The type library gives the calls in the proposal. What it does not say, and
the probe must settle:
- which selection marks shell, draft, rib, linear pattern, Hole Wizard,
  cosmetic thread and split expect (and whether `SelectByID2` or
  `IEntity.Select4` is needed for each);
- whether `InsertFeatureShell` (no return value) is detected by the feature
  count or the volume, and what `Outward` does to the measured volume;
- `InsertMultiFaceDraft`'s `PropType` values and which way `FlipDir` turns;
- `InsertRib`'s `ReferenceEdgeIndex` and material direction for a single
  line, and `IsNormToSketch`;
- `FeatureLinearPattern5`'s direction names for an edge, an axis and a
  plane, and whether patterning a cut works here (circular patterns of
  cuts fail);
- `HoleWizard5`'s index values (`GenericHoleType`, `StandardIndex`,
  `FastenerTypeIndex`), how a size string is matched, which `Value1..12`
  hold the depths, how extra hole positions are added (the hole's position
  sketch), and whether a tapped hole gets its cosmetic thread;
- `InsertCosmeticThread3`'s `Standard` and `EndType` values;
- `InsertCombineFeature` operation codes and body arguments;
- `PreSplitBody` / `PostSplitBody2` with a plane selected, and whether
  `Origins` and `SavePaths` can be empty to keep the bodies in the part.

## Goals / Non-Goals

**Goals:**
- Eight tools, each a single SOLIDWORKS feature, resolving every face, edge
  and body before building, reading the feature's name back and measuring
  its change.
- A feature that changes nothing is an error and is removed (as for a cut
  that removes nothing).
- Each checked live against a hand volume or count.

**Non-Goals:**
- Multi-thickness shells, draft analysis, parting-line or step drafts,
  drafted ribs, sketch/curve/table/variable patterns, Hole Wizard slots and
  advanced holes, modelled threads, split by sketch or to files, indent and
  intersect.

## Decisions

### D1. A new module, one mixin

`adapters/solidworks/part_features.py`: pure helpers first (validation,
units, payloads, hole size tables), then `SolidWorksPartFeaturesMixin`.
`features.py` is already 3 500 lines; the new features share only the
measurement and selection helpers, which they import. Tools go in a new
`tools/part_features.py` registered beside the modeling tools, so
`modeling.py` does not grow further.

### D2. Measure, then judge

Each tool reads the volume, bounding box and body count before and after
(the existing measurement helper) and returns `measured_change`. Unlike the
extrude tools, where measurement is best effort, these tools use it to
decide: a feature with no volume or body-count change is an error, and the
feature is deleted (`EditDelete` on it) so the tree is left as it was. A
cosmetic thread is the exception: it changes no volume, so it is checked by
the feature count and its read-back callout.

### D3. Faces, edges and bodies by point

As elsewhere: faces are `face_id`s or `[x, y, z]` mm points
(`FaceEdgeSelector.face_at_point`), edges are points on them (the nearest
edge of the face, as `add_mesh_control` does), bodies are a point on any of
their faces (as `get_body_mass_properties`). Planes and axes are names.
Everything is resolved before the first selection.

### D4. Holes

`add_hole` takes the hole type, standard and size as words and maps them to
`HoleWizard5` indexes in a table built from the probe (only the standards
and types the probe confirms are offered). The first point is where the
face is picked; the others are added as points in the hole's position
sketch, then the sketch is closed, as SOLIDWORKS' Hole Wizard does. The
reply reads back each diameter and depth from the feature's dimensions, so
the agent can check against a standard table. If extra positions cannot be
added through the API, `add_hole` takes one point and the docs say to
pattern the hole.

### D5. Combine and split

`combine_bodies` maps `add`, `subtract`, `common` to the operation codes the
probe finds. `split_body` keeps every piece in the part (no files);
afterwards `get_body_mass_properties` lists them, and the reply includes
each piece's volume.

### D6. Support levels

New tools start `_beta` like the existing pattern and mirror tools, and
become stable once their live tests pass, per the existing rule (a stable
tool needs a live test that names it).

### D7. The mock

The mock keeps its canned 10 mm block and computes simple volumes: a shell
removes the inner box, a draft tapers the side faces, a rib adds its
triangle, a linear pattern multiplies the seed's volume change, a hole
removes a cylinder, a combine and a split change the body count. Enough to
test shapes and errors without SOLIDWORKS.

## Risks / Trade-offs

- **Hole Wizard is index driven.** `HoleWizard5`'s indexes are enums whose
  meaning varies by standard; only probed combinations are offered, and an
  unknown size lists the known ones.
- **Selection marks.** Shell, draft and split need several selections with
  marks; a wrong mark gives a feature that does nothing. The measured change
  catches it.
- **Patterns of cuts.** Circular patterns of cuts fail; if linear patterns
  of cuts also fail, `pattern_linear` refuses cuts with the same message and
  the docs say to pattern the sketch (`sketch_linear_pattern`) and cut once.
- **Drafts on the wrong side.** `FlipDir` decides whether faces lean in or
  out; the reply's volume change shows which (smaller for inward on a
  block), and the docs say so.

## Migration Plan

Additive: no existing tool changes. Rollback is reverting the change.

## Open Questions

To be settled by the probe (task 1.1), one case per process:
1. Selection marks and calls for shell, draft, rib, pattern, hole, thread,
   combine and split.
2. `InsertMultiFaceDraft` `PropType` and `FlipDir`; `InsertRib`
   `ReferenceEdgeIndex`.
3. `FeatureLinearPattern5` direction names; patterns of cuts.
4. `HoleWizard5` indexes, sizes, depth values, extra positions and tapped
   holes' cosmetic threads.
5. `InsertCosmeticThread3` codes; `InsertCombineFeature` codes;
   `PostSplitBody2` arguments.
