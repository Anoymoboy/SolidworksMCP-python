# Design

Probe evidence: `spikes/surfacing/probe_*.py` (SOLIDWORKS 2025, late
binding, 2026-11-20/21). Enum values come from `swconst.tlb`.

## D1. Return values lie; measure instead

`FeatureExtruRefSurface3`, `InsertLoftRefSurface2`, `InsertNetBlend`,
`InsertExtendSurface` and `InsertOffsetSurface` built their feature and
still returned `None` (the `IModelDoc2` ones are void). Every tool
therefore compares the feature tree and the sheet bodies before and
after, and reports the new feature by name. When nothing new appears it
raises with the selection it used. Surface areas come from summing
`IFace2.GetArea` over a body's faces; solids from `GetMassProperties`.

## D2. Selection marks

| Feature | Selection |
|---|---|
| Extruded / revolved / planar surface | the sketch, mark 0 |
| Swept surface | profile sketch mark 1, path mark 4 (as `create_sweep`) |
| Lofted surface | profiles mark 1 in order; guides mark 2 |
| Boundary surface (`InsertNetBlend` type 2) | direction-1 curves mark 1, direction-2 curves mark 2 |
| Knit (`InsertSewRefSurface`) | each surface body mark 1 (mark 0 builds nothing) |
| Fill (`InsertFillSurface2`) | each boundary edge mark 1 (mark 0 builds nothing) |
| Thicken (`FeatureBossThicken`) | the surface body mark 1 (body mark 0, face or feature: nothing) |
| Trim | see D4 |
| Untrim, extend, offset, delete face | face or edge, mark 0 |
| Move face (`InsertMoveFace3`) | faces mark 1; translate direction mark 2; rotate axis mark 4 |
| Face fillet | `ISimpleFilletFeatureData2.SetFaces(1, …)` and `SetFaces(2, …)` |

Bodies and faces are selected with `Select2`/`Select4` and a
`SelectData` carrying the mark (`IEntity.Select4` needs a real
`SelectData`).

## D3. Surfaces from sketches

- Extrude: `FeatureExtruRefSurface3(Sd=True, Dir=False, StartCond=0,
  OffsetVal=0, T1, T2, D1, D2, …, CapEnd1, CapEnd2, DeleteOriginalFace,
  KnitResult)`; T1/T2 are `swEndConditions_e` (6 = mid plane). An arc
  r 40 extruded 50 mm gave 6283.185 mm² (π·40·50).
- Revolve: `InsertRevolvedRefSurface(angle_rad, reverse, angle2_rad,
  rev_type)` about the sketch's centerline.
- Planar: `IModelDoc2.InsertPlanarRefSurface()` (not on the feature
  manager) on a closed sketch or a closed set of edges.
- Sweep: `InsertSweepSurface3` (14 args), path mark 4.
- Loft: `IModelDoc2.InsertLoftRefSurface2(closed, keep_tangency,
  force_non_rational, tess_factor, start_match, end_match)`.
- Boundary: `SetNetBlendCurveData(dir, index, tangency, 0, 1, True)` per
  curve, `SetNetBlendDirectionData(dir, 32, 0, False, False)` per
  direction, then `InsertNetBlend(2, n1, n2, False, 0.0001, False, True,
  True, True, False, -1, -1, False, -1, False, False, -1, False, -1,
  True)`. Two 3D-sketch splines 50 mm apart gave Boundary-Surface1,
  2686.573 mm².

## D4. Trim

As the SOLIDWORKS sample: select the trim tool (standard) or every
surface (mutual), call `PreTrimSurface(mutual, split_system=True,
False, remove_picked)`, pick each piece with
`IModelDocExtension.SelectByID2("", "SURFACEBODY", x, y, z, True, 0,
null, 0)` at a point on it, then `PostTrimSurface(sew)`. The picked
piece is kept when `remove_picked` is False and removed when True.
`SelectByID2` returns False for these picks even when they register.
`GetPreTrimmedBodies` returned no pieces, so it is not used. A 100 mm
square trimmed by a crossing wall at x = 0 kept the picked half (5000
mm²).

## D5. Knit, fill, thicken

- `InsertSewRefSurface(gap_filters, try_form_solid, merge_entities,
  tolerance_m, max_gap_m)`. Knit to a solid when the set closes.
- `InsertFillSurface2(1, 0, None, None, None, None)` on boundary edges
  mark 1 patched the open top of a knitted box (400 mm²).
- `FeatureBossThicken(thickness_m, direction, 0, fill_volume, merge,
  True, True)`, direction `swThickenDirection_e` (0 side 1, 1 side 2,
  2 both). The r 40 arc surface thickened 2 mm on side 1 gave
  12880.53 mm³ (outward). `fill_volume` fills a closed knitted set.

## D6. Untrim, extend, offset

- `InsertUntrimSurface2(face_type, edge_type, distance_pct, merge,
  trim_opposite)`; face types `swFaceUntrimType_e` (0 all, 1 internal,
  2 external), edge types `swEdgeUntrimType_e` (1 connect end points,
  2 extend edges).
- `IModelDoc2.InsertExtendSurface(linear, end_cond, distance_m)` on an
  edge (that edge) or a face (all its edges): a 40 × 30 plate extended
  10 mm gave 1500 mm² from an edge and 3000 mm² from the face.
- `IModelDoc2.InsertOffsetSurface(distance_m, reverse)` on faces.

## D7. Faces and fillets

- Move face: `InsertMoveFace3(type, reverse, angle_rad, distance_m,
  None, None, end_cond, 0)`, types 0 offset, 1 translate, 2 rotate. A
  40 × 30 × 20 block's top offset 5 mm: 24000 → 30000 mm³.
- Delete face: `IModelDoc2.InsertDeleteFace2(option)` (0 delete, 1
  delete and patch, 2 delete and fill). Deleting a block's top turns it
  into an open surface body (5 faces, 4000 mm²).
- Edge fillet on a surface body: `FeatureFillet3` with the edge mark 1
  works (L-shaped surface 2100 → 2035.619 mm²).
- Face fillet: `FeatureFillet3` refuses (obsolete since 2020 for face
  fillets). Use `CreateDefinition(swFmFillet=1)`, `Initialize(2)`,
  `SetFaces(1, faces)`, `SetFaces(2, faces)`,
  `ConicTypeForCrossSectionProfile = 0`, `DefaultRadius`,
  `TrimAndAttachSurfaces`, `CreateFeature`. The side is set afterwards:
  `ReverseFaceNormal(1|2)` through `ModifyDefinition` (ignored at
  creation); with a side point every pair is tried and the round
  nearest the point kept.
- Move face without references: translate by `TranslationParams`,
  rotate by `RotationParams` (origin + angles).
- Cut with surface: `InsertCutSurface(flip, 0, True, False, bodies,
  error)` with the surface or plane selected; a block cut at mid
  height kept 12000 of 24000 mm³.

## D8. Curves

- 3D spline: `ISketchManager.CreateSpline2(VARIANT(VT_ARRAY|VT_R8,
  xyz…), False)` in a 3D sketch.
- Curve through XYZ points: `InsertCurveFileBegin`, a
  `InsertCurveFilePoint(x, y, z)` per point, `InsertCurveFileEnd` →
  feature `CurveInFile`.
- Projected: two sketches selected, `InsertProjectedSketch2(0)` →
  `RefCurve`.
- Helix: a circle sketch selected, `InsertHelix(reversed, clockwise,
  tapered, outward, defined_by, height, pitch, revolutions, taper,
  start_angle)`.
- Composite: `InsertCompositeCurve` needs connected entities; two
  unconnected sketches built nothing (to be checked with connected
  ones in phase 1).

## D9. Finding faces and edges

Tools take points in mm. A face is the one whose
`GetClosestPointOn(point)` is within 0.01 mm, searched over solid and
sheet bodies; an edge likewise. `list_faces` adds sheet bodies, each
face tagged with its body name and kind, so an agent can find points.
`list_surface_bodies` reports each sheet body's open edges, from
`IEdge.GetTwoAdjacentFaces2` (an edge with one face is open).
