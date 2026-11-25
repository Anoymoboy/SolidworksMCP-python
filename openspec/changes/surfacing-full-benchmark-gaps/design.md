# Design

## Context

The 2026-11-23 benchmark run proved several COM routes in spikes
(`spikes/surfacing/benchmark/a1001_*`, `b1001_*`, `c1001_*`, `d1001_*`,
`h1001_*`, `j1001_*`). One route is still unknown: boundary-surface end
conditions through the API. Everything else here wraps a call that worked
live. All COM work goes through `_handle_com_operation` / `_sf_build` as the
earlier surfacing tools do.

## Goals / Non-Goals

Goals: every benchmark step doable with MCP tools; the full benchmark replayable as a
live test. Non-goals: GUI automation inside the server; a general
"edit any feature definition" tool.

## Decisions

### D1. Boundary end conditions: research first, refuse rather than guess

Observed: `SetNetBlendCurveData(dir, idx, type, draft, length, applyAll)`
before `InsertNetBlend` / `InsertNetBlend2` changed nothing (the area stayed
at the no-condition 2,386.45 mm²); `GetDefinition` returns an
`IBoundaryBossFeatureData` whose getters work, but `ModifyDefinition`
returned False even with no change made, after `AccessSelections` with a
null component. The GUI applied the same settings (3,064.40 mm²).

Task 1.1 probes, in order, until one reads back the settings and changes
the area:
1. `SetNetBlendCurveData` with the enum values from swconst
   (`swBoundaryBossTangencyType_e`: none 0, normal to profile 1, direction
   vector 2, tangency to face 3, curvature to face 4), calling it after the
   selections are made in the order SolidWorks records them (direction 1
   curves on mark 1, a direction vector plane on another mark), and with
   `SetNetBlendDirectionData` per direction;
2. `ModifyDefinition` with the definition taken from
   `IFeature.GetDefinition` without `_flag` method flagging (the flagged
   proxy may change how the definition is marshalled), and with
   `AccessSelections(model, None)` passed as a true COM null;
3. the macro recorder: record the GUI edit and replay what it calls.

Probe results so far (2026-11-23, `spikes/surfacing/benchmark/probe_boundary_*.py`):
- The getters only read real values after `AccessSelections`; before it
  every curve reads 0. On the GUI-built Q15 surface they read curvature to
  face (4), other geometry (2), 30° and 0.5 correctly.
- `ModifyDefinition` returns True on that GUI-built surface (a tangent
  length change took), but False on every API-built one (`InsertNetBlend`
  or `InsertNetBlend2`), even with nothing changed.
- So probes 1 and 2 fail for API-built features.
- Probe 3 (macro recorder, `spikes/surfacing/benchmark/read_swp.py` reads the
  .swp): the GUI build is recorded as selections with packed marks (curve i
  of direction d: `d_bit | (i + 1) << 13`; its tangency face `| 256`; its
  direction-vector plane `| 128`), then `SetNetBlendCurveData` with a signed
  draft (negative = reversed), `SetNetBlendDirectionData` for both
  directions and `InsertNetBlend2`. Alignment is not recorded.
- From Python (late-bound, typed wrapper, VT_I2 integers, or Python
  selections followed by a macro doing only the net-blend calls) the curve
  data is ignored: 2,386.45 mm² every time. Run entirely inside SOLIDWORKS
  (`RunMacro2` on the recording or on a text `.swb` copy) the edge's
  curvature to face and length apply, but the direction-vector curve's draft
  and length do not: 4,772.41 mm², not the GUI's 3,064.40. `ModifyDefinition`
  still refuses the macro-built feature.
- Outcome: no API route reproduces the benchmark's boundary surface. The tool
  refuses end conditions (D1 fallback below).

If none works the tool keeps `end_condition` in its schema but refuses any
value other than `none` with an error naming the gap, and the docs say the
condition must be set in the GUI. The benchmark replay then records Q14-Q17 as
not reproducible.

Model edges as curves use `_sf_pick` + `_sf_select_entity` on mark 1. Never
select a single sketch segment for a boundary curve: that crashed
SolidWorks 2025 once in `InsertNetBlend`. The tool selects whole sketches
only, and its description tells callers to put a lone curve in its own
sketch.

### D2. Ruled surface

`IFeatureManager.InsertRuledSurfaceFromEdge2(type, length, ...)` with the
edges selected on mark 4 and the reference plane on mark 1 (marks 0, 1, 2
build nothing; vector input fails). The call ignores angle, length and the
flip flags, and records the type shifted by one (type 2 asked, 3 stored).
After insert, set `Type`, `Angle`, `Distance` through the feature's
`IRuledSurfaceFeatureData` and `ModifyDefinition` (this one works). The
flip is the angle: `angle` and `180 + angle` give the two sides (210° gave
down-and-outward for 30°). The tool tries the side the caller asks for and
checks the far edge's position against the edge, as `add_surface_fillet`
does for its side.

### D3. Delete hole

`IModelDoc2.InsertDeleteHole()` with an edge of each hole selected
(`_sf_select_entity`, mark 0). It returns None but builds a `DeleteHole`
feature; `_sf_build`'s feature diff reports it.

### D4. Cavity volume

Volume of the unshelled solid (suppress the part's Shell feature, rebuild,
read the body, unsuppress) minus the shelled solid, each intersected with
a temporary box from `IModeler.CreateBodyFromBox3`. Its array is
`[base centre xyz, axis xyz, width, length, height]`: the first point is
the centre of the base face, not of the box. Intersect with
`IBody2.Operations2(15901, box, byref int)`. The part must have exactly
one Shell feature; otherwise the tool errors and says so.

### D5. Filled surface options

Task 1.2 first looked like the options worked (8,396.46 / 8,395.23 /
8,393.04 mm²), but those fills ran one after another on the same loop, each
next to the last. On a clean loop every combination of `InsertFillSurface2`
`Options` (bit 1 optimize) and `VCurvatureControlType` (`swContactType_e`
per edge) gave the same 8,396.46 mm². `IFillSurfaceFeatureData` reads and
`ModifyDefinition` accepts `SetCurvatureControl(edge, type, all)` and
`OptimizeSurface`, but the fill then loses its body, even for contact with
optimize. So, like D1, the tool builds contact without optimize and refuses
the rest with an error. Sketch curves as fill boundaries are left out.

### D6. Sketch geometry, ellipse angle, arc direction

`get_sketch_geometry` reads `ISketch.GetSketchSegments`, the sketch's
`ModelToSketchTransform.Inverse()` for part coordinates (flag `Inverse`),
`ConstructionGeometry` as a property, `GetPoints2` for spline fit points,
`GetCenterPoint2` / `GetMajorPoint2` / `GetMinorPoint2` for ellipses, and
`GetConstrainedStatus`. `add_ellipse` passes a rotated major point to
`CreateEllipse`; `add_arc` passes `direction` (+1 / -1) to `CreateArc`.

### D7. Model dimensions

The walk already reaches every feature. The benchmark's empty result did not
reproduce on a fresh server (37 found on Part-H1001, likely the stale
pre-restart server). The real defect: a revolve repeats its sketch's
dimensions, so each was listed twice. De-duplicate by `FullName`, keeping
the first feature that shows it.

## Risks / Trade-offs

- D1 may have no API route; the tool then refuses rather than silently
  ignoring the condition, which is what cost the benchmark time.
- D4 suppresses a feature briefly; an error mid-way must unsuppress it
  (finally block) so the part is left as found.
