# Proposal

## Why

The modeling tools can sketch, extrude, revolve, cut, fillet, chamfer,
mirror and make circular patterns, but several features that most real
parts use are missing, so an agent has to fall back on VBA or give up:

- **Shell**: hollowing a part to a wall thickness (housings, covers, cups).
- **Draft**: tapering faces for moulding or casting.
- **Rib**: a thin web from an open sketch (brackets, stiffeners).
- **Linear pattern**: only circular patterns exist; rows and grids of holes
  or bosses cannot be made.
- **Hole Wizard holes**: standard simple, counterbored, countersunk and
  tapped holes by size (M6, 1/4-20), and cosmetic threads.
- **Multi-body operations**: combining (add, subtract, common) and splitting
  bodies.

The SOLIDWORKS type library (2025, read 2026-12-04) has the calls:
- `IModelDoc2.InsertFeatureShell(Thickness, Outward)` with the faces to
  remove selected;
- `IFeatureManager.InsertMultiFaceDraft(Angle, FlipDir, EdgeDraft,
  PropType, IsStepDraft, IsBodyDraft)` with the neutral face and the faces
  to draft selected;
- `IFeatureManager.InsertRib(Is2Sided, ReverseThicknessDir, Thickness,
  ReferenceEdgeIndex, ReverseMaterialDir, IsDrafted, DraftOutward,
  DraftAngle, IsNormToSketch, IsDraftedFromWall)` on a selected sketch;
- `IFeatureManager.FeatureLinearPattern5` (22 arguments, two directions by
  name);
- `IFeatureManager.HoleWizard5` (27 arguments: hole type, standard,
  fastener type, size, end condition, depths) on a selected face;
- `IFeatureManager.InsertCosmeticThread3(Standard, StandardType, Size,
  Diameter, EndType, Depth, Note)` on a selected circular edge;
- `IFeatureManager.InsertCombineFeature(OperationType, MainBody, ToolVar)`;
- `IFeatureManager.PreSplitBody` / `PostSplitBody2` to split bodies with a
  plane or surface.

## What Changes

Eight new tools (242 → 250), each reporting the `measured_change` block the
solid feature tools already give (volume, bounding box and body count
before and after), so a feature SOLIDWORKS accepted without doing anything
is caught:

- **`add_shell`**: hollow the active part to `thickness_mm`, removing the
  given faces (none: a closed hollow), inward or `outward`.
- **`add_draft`**: draft the given faces by `angle_deg` about a neutral
  face or plane, with `reverse` for the other way.
- **`add_rib`**: a rib from the last closed sketch (an open contour) with
  `thickness_mm`, one or both sides, parallel or normal to the sketch,
  `reverse_material` when it grows away from the walls.
- **`pattern_linear`**: features in one or two directions (an edge or a
  reference axis or plane by name), with `count` and `spacing_mm` each.
- **`add_hole`**: an ISO Hole Wizard hole (`simple`, `counterbore`,
  `countersink` or `tapped`) by `size`, at one or more points on a planar
  face; tapped holes get a cosmetic thread. (ANSI sizes and the end
  conditions not checked live are left for later.)
- **`add_cosmetic_thread`**: a cosmetic thread on a circular edge (a shaft
  end or a hole rim), by size and length.
- **`combine_bodies`**: `add`, `subtract` or `common` of solid bodies named
  by a point on each.
- **`split_body`**: split the solid bodies with a reference plane (or a
  surface body), keeping every piece.

Also: the usage skill and the modeling catalog cover them; the support
levels, hints and error classifier know them.

Not in this change: shell with different wall thicknesses per face,
draft analysis, parting-line and step drafts, ribs with draft, patterns
driven by a sketch, curve or table, variable patterns, Hole Wizard slots,
pipe threads and advanced holes, thread features (modelled threads), split
by sketch or saving split bodies to files, and indent or intersect
features.

No breaking changes: existing tools are unchanged.

## Capabilities

### New Capabilities
- `tools/part-features`: shell, draft, rib, linear pattern, Hole Wizard
  holes, cosmetic threads, combining and splitting bodies.

### Modified Capabilities
- `agents/usage-skill`: the cross-tool requirement adds the new part
  features to the build workflow.

## Impact

- **Touches COM/adapter code.** New adapter methods on the base interface,
  the circuit-breaker and connection-pool wrappers, the mock adapter and a
  new mixin (`adapters/solidworks/part_features.py`). All COM calls stay on
  the connect thread through `_handle_com_operation`, with the settle pause.
- Tools: `tools/modeling.py` (or a new `tools/part_features.py`) gains eight
  tools; `tool_hints.py`, `support_levels.py`, `error_classifier.py`.
- Docs: the modeling catalog, tool counts, API coverage, the pitfalls
  catalogue and the usage skill.
- Tests: unit tests on the mock and fake COM objects at 100 % coverage, and
  live tests checked against hand-computed volumes and counts.
