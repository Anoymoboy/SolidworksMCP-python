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

## Probe findings (2026-12-04, SOLIDWORKS 2025)

From `spikes/features/probe_part_features.py`, one case per process; every
volume below matched the hand value to the last digit printed:
- **shell** (50 x 40 x 30 block, top face removed, 2 mm): the face selected
  with `IEntity.Select4` at mark 0, `IModelDoc2.InsertFeatureShell(0.002,
  False)` returns nothing but builds `Shell1`: 13 632 mm3 inward,
  16 032 mm3 with `Outward` True.
- **draft** (40 x 40 x 20 block, sides 5 deg about the bottom): neutral face
  at mark 1, faces to draft at mark 2, `InsertMultiFaceDraft(rad, FlipDir,
  False, 0, False, False)` returns the feature. `FlipDir` False widened the
  block upwards (34 881 mm3); True narrowed it (29 282 mm3). So the tool
  reports which way it went from the volume change.
- **rib** (an L of two plates, a line across the inside corner at z 20):
  the sketch selected by name (`SelectByID2(name, "SKETCH", ..., mark 0)`),
  `InsertRib(True, False, 0.003, 0, False, False, False, 0, False, False)`
  returns nothing but builds `Rib1`, +600 mm3.
- **pattern** (100 x 40 x 5 plate, a 6 mm cut hole): seed selected at mark
  4, the direction at mark 1 (and 2 for the second); `DName1` empty for an
  edge, the plane's or axis's name otherwise. Patterning a cut works here
  (unlike the circular pattern): 4 at 20 mm removed 3 more holes
  (-424.115 mm3), 4 x 2 at 20 / 15 mm 7 more (-989.602). A plane's normal
  and an edge ran +x; `create_axis("x")` ran -x, so the instances fell off
  the plate and nothing changed until `FlipDir1` was set: the "changed
  nothing" error must suggest `reverse`.
- **hole** (60 x 40 x 20 block, top face picked with `SelectByID2("",
  "FACE", x, y, z, ..., mark 0)`): `HoleWizard5` returns the feature.
  - simple: `(2 swWzdHole, 8 ISO, 143 drill sizes, "Ø10.0", 1 through all,
    0.010, 0)`: -1 570.796 mm3; reads back `ThruHoleDiameter` 0.010 and
    `ThruHoleDepth` 0.020;
  - counterbore: `(0, 8, 139 socket head cap, "M6", 1, 0.0066, 0)`: reads
    back 11 mm x 6.4 mm, -1 073.495 mm3 (hand 1 073.50);
  - countersink: `(1, 8, 141 CTSK flat head, "M6", 1, 0.0066, 0)`: reads
    back 12.6 mm at 90 deg, -805.819 mm3 (hand 805.82);
  - tapped: `(4, 8, 147 tapped hole, "M6x1.0", 0 blind, 0.005, 0.012)`.
    With every `Value` 0 the thread came out 2 in. (50.8 mm) and cut
    29 905 mm3; `Value1` is the thread depth and `Value6` the drill angle
    (radians). With `Value1` 0.010 and `Value6` 118 deg it reads back a 6 mm
    thread 10 mm deep and removed 331.845 mm3: the hole is cut at the
    thread diameter to the thread depth, then the tap drill below it, then
    the drill point (hand 331.84). The cosmetic thread is set afterwards:
    `CosmeticThreadType = 1` on the `IWizardHoleFeatureData2` after
    `AccessSelections(model, null)`, then `ModifyDefinition(data, model,
    null)`, both nulls `VT_DISPATCH` (pitfall #11).
  - More positions (phase C probe): the hole's first sub-feature is its
    position sketch (one point; the second is the profile). Select it,
    `EditSketch`, map each model point into it with
    `ModelToSketchTransform` (`IMathUtility.CreatePoint` and
    `MultiplyTransform`, flagged as methods), `CreatePoint`, then
    `InsertSketch(True)` and `EditRebuild3`: two 10 mm through holes from one
    feature removed 3 141.6 mm3 exactly. The picked point landed at
    -15.07 mm for -15 (the pick is approximate), so the tool sets every
    point's coordinates and reads them back.
  - blind simple hole: with every `Value` 0 it cut 10 134 mm3 for a
    10 x 12 mm hole; `Value2` is its drill angle. With 118 deg it removed
    1 021.13 mm3 (hand: cylinder 942.48 + drill point 78.65). A blind simple
    hole reads back no diameter or depth.
  - A tapped hole whose thread is as deep as the hole (M6, 12 mm deep,
    12 mm thread) built a feature that cut nothing (caught and deleted by
    the change check); with a 10 mm thread it cut 331.84 mm3 per hole. The
    default thread is the smaller of twice the size and the depth less two
    pitches, and a thread as deep as the hole is refused.
  - Not probed, so not offered in this change: ANSI holes, blind
    counterbores and countersinks, through tapped holes, a cosmetic thread
    up to a face.
- **thread** (20 mm shaft, M20 on its end edge at mark 0):
  `InsertCosmeticThread3(8, "Machine Threads", "M20", 0.0175, 0, 0.030, "")`
  returns the feature, which hangs under the extrusion (the top-level
  feature count does not change). Reads back `ThreadCallout` "M20",
  `BlindDepth` 0.030 and the standard's minor diameter 17.252 mm (it
  ignores the one passed). Volume unchanged.
- **combine** (two 20 mm cubes overlapping 10 mm, separate bodies):
  `swBodyOperationType_e` 15903 add, 15902 cut, 15901 intersect. Subtract
  takes the main body and the others as `ToolVar`; add and common return
  nothing that way and need a `VT_DISPATCH` null main body with every body
  in `ToolVar`. 12 000 / 4 000 / 4 000 mm3.
- **split** (40 x 20 x 20 block across the Right Plane): the plane at mark
  1, `PreSplitBody()` returns the pieces, then `PostSplitBody2(pieces,
  False, origins, paths, "")` with one `VT_DISPATCH` null origin and one
  empty path per piece (empty arrays, `Empty` and `None` all return
  nothing): two bodies of 8 000 mm3. With a plane that misses the part,
  `PreSplitBody` still returns the body and `PostSplitBody2` builds a split
  that changes nothing (phase D): the change check deletes and reports it.
- **bodies by point** (phase D): the face at the point, then
  `IFace2.GetBody()` (flagged as a method) and `IBody2.Name`.

## Open Questions

All settled above. The original list:
1. Selection marks and calls for shell, draft, rib, pattern, hole, thread,
   combine and split.
2. `InsertMultiFaceDraft` `PropType` and `FlipDir`; `InsertRib`
   `ReferenceEdgeIndex`.
3. `FeatureLinearPattern5` direction names; patterns of cuts.
4. `HoleWizard5` indexes, sizes, depth values, extra positions and tapped
   holes' cosmetic threads.
5. `InsertCosmeticThread3` codes; `InsertCombineFeature` codes;
   `PostSplitBody2` arguments.
