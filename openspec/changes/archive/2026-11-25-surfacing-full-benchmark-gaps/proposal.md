# Proposal

## Why

On 2026-11-23 the full surfacing benchmark (17 questions, three problem sets plus
three single questions) was worked through with the surfacing tools merged
in PR #29-#32. 13 of 17 were answered correctly. Q15-Q17 were not finished in time
(Q16 and Q17 were estimates), and one of Q7, Q8 or Q11 is probably the
fourth miss; the benchmark did not say which.

Almost every question needed a standalone COM script, the SolidWorks GUI,
or both. The time went on these gaps:

| Benchmark question | Gap | Workaround used |
|---|---|---|
| Q3: fill the pad's two slots "with no trace" | no tool deletes a hole in a surface; `untrim_surface` fails because each slot crosses the pad's face seam, so it is a notch in each face, not a hole | script: `IModelDoc2.InsertDeleteHole` on the slot edges |
| Q6, Q7: build curves from the given sketches | no tool reads a sketch's geometry (segments, fit points, ellipse axes, construction flags) | script read `ISketch.GetSketchSegments` and transformed points to the part |
| Q9: 30° tapered surface around the cockpit rim | no ruled-surface tool; `InsertRuledSurfaceFromEdge2` only builds with the edge on mark 4 and the plane on mark 1, ignores its angle, length and flip, and needs `ModifyDefinition` afterwards (210° gives down-and-outward) | script, then definition edits |
| Q10: sweep a 10 x 15 ellipse with its long axis across the handle | `add_ellipse` puts the major axis along x only; `create_sweep` (solid) takes no guide curves | script redrew the ellipse; swept a surface with a guide, capped and knitted it |
| Q11: dimension `B` and the fluid volume below the MAX line | `list_model_dimensions` returned no dimensions on a part with 14 (`B@Sketch1` among them); no tool measures a cavity's volume below a level | script read `GetFirstDisplayDimension`; script subtracted the shelled body from the unshelled one and split it with a temporary box |
| Q13, Q14: the handle-hole profile (R74/R25/R26/R120 arcs, all tangent) | `add_arc` cannot choose which way an arc runs | script `CreateArc` with a direction |
| Q14, Q15: blend surfaces with edge conditions | `create_boundary_surface` takes sketch names only, not model edges, and has no end conditions. In the API, `SetNetBlendCurveData` before `InsertNetBlend`/`InsertNetBlend2` was ignored, and `ModifyDefinition` on the feature's `IBoundaryBossFeatureData` returned False even with nothing changed | the SolidWorks GUI, driven by computer use |
| Q16: the side fills (curvature control contact, optimize surface) | `create_filled_surface` has no curvature control or optimize option and takes model edges only | not reached |
| Q17: complete, thicken 0.8 mm inward, ABS | depended on Q14-Q16 | not reached |

Inserting a boundary surface by script also crashed SolidWorks once when a
single sketch segment was on the selection; selecting the whole sketch
(the arc alone in its own sketch) did not.

## What Changes

New tools (surfacing):
- `create_ruled_surface`: a ruled surface from model edges picked by
  points. Types: tangent to surface, normal to surface, tapered to vector,
  perpendicular to vector, sweep. Tapered and perpendicular take a
  reference plane, an angle and a side; all take a distance.
- `delete_hole`: close holes in a surface body, picked by a point on an
  edge of each hole's loop, including holes that cross a face seam.
- `measure_cavity_volume`: read-only. The volume inside a shelled part
  below (and above) a level, for fill and air-space questions.

New tool (sketching):
- `get_sketch_geometry`: read-only. A sketch's plane, its segments (kind,
  construction flag, length, ends, centre, radius, ellipse axes, spline fit
  points), in sketch mm and part mm, and whether it is fully defined.

Changed tools:
- `create_boundary_surface`: each curve may be a sketch, a curve feature or
  a model edge picked by a point. End conditions are refused with a clear
  error saying to set them in the SOLIDWORKS GUI: task 1.1 found no API
  route (design.md D1), so the tool no longer builds a different surface
  silently.
- `create_filled_surface`: `curvature_control` and `optimize_surface` are
  accepted but only contact without optimize is built; the rest is refused
  with a clear error (task 1.2 found the API ignores them).
- `add_ellipse`: an optional major-axis angle (or major-axis end point), so
  the long axis can run along y or any direction.
- `add_arc`: an optional `direction` (`counterclockwise` default,
  `clockwise`).
- `create_sweep` (solid): `guide_curves`, `guide_edge_points_mm` and
  `orientation`, as `create_swept_surface` already has.
- `list_model_dimensions`: lists every feature's and sketch's display
  dimensions (fixes the empty result on Part-H1001).

Live evidence: a replay of the full benchmark using only MCP tools, skipped when
the benchmark parts are not present.

## Capabilities

### New Capabilities

- `tools/sketch-geometry`: reading a sketch's geometry, and the ellipse and
  arc orientation options.
- `tools/model-dimensions`: `list_model_dimensions` covers every feature's
  and sketch's dimensions (no spec covered this tool before).

### Modified Capabilities

- `tools/surfacing`: ruled surface, delete hole, cavity volume, boundary
  end conditions, filled-surface options, solid sweep guides.

## Impact

- Adapters: `adapters/solidworks/surfacing.py`, `surface_edits.py`,
  `surface_extras.py`, the sketch and dimension mixins, `base.py`,
  `circuit_breaker.py`, `connection_pool.py`, `mock_adapter.py`,
  `mock_surfacing.py`.
- Tools: `tools/surfacing.py`, the sketching and dimension tool modules,
  `tool_hints.py`, `support_levels.py`.
- Docs: surfacing tool catalog, the skill's surfacing section, COM pitfall
  #53, API coverage, progress files.
- Tests: unit tests beside each module; live tests per option; the full
  benchmark replay in `tests/live/`.
