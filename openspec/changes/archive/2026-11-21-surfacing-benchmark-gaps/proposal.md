# Proposal

## Why

On 2026-11-21 the four questions of the surfacing sample benchmark were worked
through with the surfacing tools (PR #29-#31). All four answers were
confirmed correct: Q1 2220.47 mm², Q2 B (352.16 mm² measured), Q3
3722.51 mm², Q4 176.11 g. Several steps still needed a standalone COM
script:

| Benchmark question | Gap | Workaround used |
|---|---|---|
| Q1: side surface swept under the imported surface's edge | `create_swept_surface` takes no guide curves and no orientation option; the benchmark needs the imported edge as a guide and the profile kept parallel to its plane | script: edge selected on mark 2, `InsertSweepSurface3` twist control 1 |
| Q1: find the imported surface's edge ends | `list_faces` only reads solid bodies (the add-surfacing spec said it SHALL include surface bodies); no tool reports an edge's ends, length or shape | script walked `GetBodies2(1)` edges |
| Q1: the footprint exists only as a sketch picture | no tool reads a sketch picture | script read the pixels, traced the outline, mapped pixels to the part |
| Q2: curvature-continuous 3 mm fillet | `add_surface_fillet` makes circular fillets only | script: `ISimpleFilletFeatureData2.CurvatureContinuous` |
| Q2: face fillet between the separate top and side surfaces | built nothing, with no hint to knit first and fillet the shared edge | knit, then edge fillet |
| Q2, Q3: the answer is one face's area | areas are per body only | script read `IFace2.GetArea` |
| Q4: mirror the surfaces | `mirror_feature` mirrors solids only | script: `InsertMirrorFeature2` on the surface body with knit on |
| Q4: cap the bottom and back | `create_planar_surface` takes a sketch or edges, not both, so a loop missing one straight segment can't be closed | oversized caps plus a mutual trim |

## What Changes

New tools (surfacing):
- `list_edges`: read-only. Every edge of the part's solid and surface
  bodies (or one body), with body, curve kind, ends, midpoint, true length,
  whether it is open (one face) and optional sample points along it.
- `mirror_surface`: mirror surface bodies about a plane, knitting the copy
  to the original by default.
- `trace_sketch_picture`: read-only. A sketch picture's placement and size,
  and the outline of its dark pixels seen from one side (bottom, top, left
  or right), as points in sketch mm and part mm, ready for `add_spline`.

Changed tools:
- `create_swept_surface` gains `guide_curves` (sketch names),
  `guide_edge_points_mm` (model edges picked by a point) and `orientation`
  (`follow_path` default, `keep_normal_constant`,
  `follow_path_and_first_guide`, `follow_first_and_second_guide`).
- `add_surface_fillet` gains `profile` (`circular` default,
  `curvature_continuous`, `conic_rho` with `rho`). A face fillet that
  builds nothing says when the two face sets are on different bodies and
  points to knitting and an edge fillet.
- `list_faces` also describes faces of surface bodies; each face gains
  `body` (name) and `body_kind` (`solid` or `surface`).

Not changed: `create_planar_surface` cannot mix a sketch with model edges.
Probed: `InsertPlanarRefSurface` built nothing from edges plus a sketch
line (selected as feature or segment, either order), nor from a composite
curve of them. The skill teaches the Q4 method instead: oversized caps,
then a mutual trim.

Close-out of `add-surfacing` (its task 4.1): a live test replays the four
benchmark questions with these tools when the benchmark files are present.
