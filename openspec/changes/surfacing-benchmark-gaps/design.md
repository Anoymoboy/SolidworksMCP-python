# Design

## D1 Sweep guides and orientation

`InsertSweepSurface3` reads the profile on mark 1, the path on mark 4 and
guide curves on mark 2. Guides can be sketches (selected by feature name)
or model edges (picked by a point within 0.01 mm, as the other surfacing
tools pick). `orientation` maps to `swTwistControlType_e`: follow_path 0,
keep_normal_constant 1, follow_path_and_first_guide 2,
follow_first_and_second_guide 3. The two guide-based options need one and
two guides; the tool refuses them otherwise. Probed on Q1: guide edge on
mark 2 with twist 1 built the benchmark's surface (2220.47 mm²).

## D2 Fillet profiles

`profile: circular` keeps today's calls (`FeatureFillet3` for edges,
`ISimpleFilletFeatureData2` for faces). Any other profile uses
`ISimpleFilletFeatureData2` for edges too: `Initialize(0)`, `Edges` set to
a `VT_DISPATCH` array, `DefaultRadius`, `PropagateToTangentFaces`,
`TrimAndAttachSurfaces`. `curvature_continuous` sets `CurvatureContinuous`;
`conic_rho` sets `ConicTypeForCrossSectionProfile = 1` and
`DefaultConicRhoOrRadius = rho` (0 < rho < 1). Probed on Q2: the
curvature-continuous edge fillet built 352.16 mm².

## D3 Surface faces in list_faces

`FaceInspector._faces` reads `GetBodies2(0)` then `GetBodies2(1)`;
`body_index` keeps counting across both. Each face gets `body` and
`body_kind`. The "no solid body" error becomes "no solid or surface body".

## D4 list_edges

One pass over the bodies; for each edge: `IEdge.GetCurveParams3` gives the
parameter range, `ICurve.Evaluate2` the start, middle and samples,
`ICurve.GetLength3` the true length, `GetTwoAdjacentFaces2` whether it is
open. Inputs: `body` (optional), `open_only`, `samples` (0-200 points per
edge), `limit` (default 200). Faces and edges are read in the same COM call.

## D5 mirror_surface

Select each surface body by name (`SURFACEBODY`, mark 256) and the plane
(mark 2), then `InsertMirrorFeature2(True, False, False, knit, 0)`.
Probed on Q4: knit on joined the copy into one body.

## D6 trace_sketch_picture

`ISketch.GetSketchPictures` gives the picture; `GetPixelmapSize` and
`GetPixelmap` (RGBA ints) the pixels; `GetPointOnSketchFromPixel` maps a
pixel to sketch metres; the inverse of `ModelToSketchTransform` maps
sketch to part. A pixel is "ink" when its alpha is above 0 and its
R+G+B is below `threshold` (default 600 of 765). For `side: bottom` each
pixel column gives its lowest ink pixel (top, left, right likewise).
`pixel_box` limits the search; `max_points` (default 60) samples the
outline evenly. Q1's footprint traced this way matched the analytic
footprint within 0.105 mm.

## D7 Edge points come from CurveParamData

`ICurve.Evaluate2` over `GetCurveParams3`'s `UMinValue..UMaxValue` gives
shifted points on straight edges (probed: a 0-10 mm line read -5..5).
`list_edges` takes the ends from `CurveParamData.StartPoint/EndPoint`, the
length from `ICurve.GetLength3`, and midpoints and samples from
`ICurve.GetTessPts` resampled by arc length.
