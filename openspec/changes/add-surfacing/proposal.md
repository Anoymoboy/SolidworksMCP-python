# Proposal

## Why

The server has no surfacing tools. An agent can draw a spline only in a 2D
sketch, cannot make a curve in space other than lines and arcs in a 3D
sketch, and cannot build, knit, trim, extend or thicken a surface body.
`list_faces` sees solid bodies only. Surfacing is the next benchmark-backed
topic area (surfacing benchmark), after sheet metal and weldments. The user
listed thirteen skills the server must cover:

| # | Skill | Phase |
|---|---|---|
| 1 | Spline creation | 1 |
| 2 | 3D curve creation | 1 |
| 3 | Boundary surface | 1 |
| 4 | Filled surface | 2 |
| 5 | Swept surface | 1 |
| 6 | Planar surface | 1 |
| 7 | Knit surface | 2 |
| 8 | Trim surface | 2 |
| 9 | Untrim surface | 2 |
| 10 | Move face | 3 |
| 11 | Extend surface | 2 |
| 12 | Fillet (on surfaces) | 3 |
| 13 | Thicken | 2 |

and asked for any other surfacing tools a surfacing part needs. Those
are: extruded, revolved and lofted surfaces, offset surface, delete face,
cut with surface, helix, projected and composite curves, and a way to
list surface bodies and read their area.

No GitHub issue. Probes (`spikes/surfacing/`, SOLIDWORKS 2025, late
binding) built every feature above. The findings are in design.md
(D1-D9).

After the tools land, the user will give practice questions. Gaps they
expose become a follow-up change, as with weldments.

## What Changes

New MCP tools, units mm and degrees, delivered in phases (one PR each,
demoed and merged before the next):

**Phase 1: curves and surfaces from sketches**
- `add_spline` takes `[x, y, z]` points in a 3D sketch (z stays 0 in a 2D
  sketch) and an optional `closed` flag.
- `create_curve_through_points`: a curve through XYZ points (Curve
  Through XYZ Points).
- `create_projected_curve`: sketch onto sketch, or sketch onto faces.
- `create_composite_curve`: join connected sketch segments and edges.
- `create_helix`: helix or spiral on a circle sketch.
- `create_extruded_surface`, `create_revolved_surface`,
  `create_planar_surface`, `create_swept_surface`,
  `create_lofted_surface`, `create_boundary_surface`.
- `list_surface_bodies`: each surface body's name, face count, area,
  open (boundary) edge count and whether it is closed; `list_faces`
  gains surface bodies.

**Phase 2: knit, fill, thicken, trim, untrim, extend, offset**
- `knit_surfaces` (optionally into a solid), `create_filled_surface`,
  `thicken_surface`, `trim_surface` (standard and mutual),
  `untrim_surface`, `extend_surface`, `offset_surface`.

**Phase 3: faces and fillets**
- `move_face` (offset, translate, rotate), `delete_face` (delete, delete
  and patch, delete and fill), `add_surface_fillet` (constant radius on
  edges of a surface body, and a face fillet between two surfaces),
  `cut_with_surface`.

**Phase 4: close-out**
- An benchmark-style end-to-end live test, archive, spec sync.

Faces and edges are picked by a point on them in mm (`face_point_mm`,
`edge_points_mm`), as the sheet metal tools do; surfaces and sketches by
name. Every tool reports what it built: feature name, and each surface
body's area, or the solid's volume.

Every tool goes through every adapter layer (base, circuit breaker,
connection pool, mock, real), the tool error boundary, support levels,
hints, the docs catalog and the usage skill.

Out of scope: freeform surface, ruled surface, radiate surface, mid
surface, surface flatten, variable-radius and full-round fillets on
surfaces, mold tools.

No breaking changes. `add_spline` keeps its 2D behaviour.

## Capabilities

### New Capabilities
- `tools/surfacing`: building and inspecting surface bodies and 3D
  curves.

### Modified Capabilities
- `agents/usage-skill`: a surfacing section.

## Impact

- **Touches COM/adapter code**: new base-adapter methods, circuit-breaker
  and pool pass-throughs, mock adapter, and new real-adapter mixins under
  `adapters/solidworks/` (`surfaces.py`, `surface_edits.py`,
  `curves.py`). New COM members include
  `FeatureExtruRefSurface3`, `InsertRevolvedRefSurface`,
  `InsertPlanarRefSurface`, `InsertSweepSurface3`,
  `InsertLoftRefSurface2`, `InsertNetBlend`, `InsertSewRefSurface`,
  `InsertFillSurface2`, `FeatureBossThicken`, `PreTrimSurface` /
  `PostTrimSurface`, `InsertUntrimSurface2`, `InsertExtendSurface`,
  `InsertOffsetSurface`, `InsertMoveFace3`, `InsertDeleteFace2`,
  `ISimpleFilletFeatureData2`, `InsertCutSurface`,
  `InsertCurveFileBegin/Point/End`, `InsertProjectedSketch2`,
  `InsertCompositeCurve`, `InsertHelix`, `ISketchManager.CreateSpline2`.
  All run on the connect thread via `_handle_com_operation`, late bound
  and method-flagged.
- Tool module: new `tools/surfacing.py`; `support_levels.py`,
  `tool_hints.py`.
- Docs: `docs/user-guide/tool-catalog/surfacing.md`, coverage rows,
  `docs/agents/com-api-pitfalls.md`.
- Tests beside each module and `tests/live/test_live_sw_surfacing.py`.
- No new dependencies.
