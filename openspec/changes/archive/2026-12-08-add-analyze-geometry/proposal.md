## Why

`analyze_geometry` has read `not_supported` since the first release. Draft
and wall thickness are the two checks a molded or cast part needs before it
is made, and both can be read from SolidWorks: face normals from the
tessellation, thickness by casting rays (`cast_rays`).

## What Changes

- `analyze_geometry` becomes real for `draft` (needs `pull_direction`;
  `min_draft_deg`) and `thickness` (`min_thickness_mm`), with a face
  `limit`. The free-form `parameters` field and the never-built `curvature`
  type go.
- planned -> stable; live-tested.

## Capabilities

### New Capabilities

- `tools/geometry-analysis`: draft and wall-thickness analysis of a part.

### Modified Capabilities

None.

## Impact

- New `adapters/solidworks/geometry_analysis.py`; base, circuit breaker,
  connection pool, pywin32 and mock adapters; `tools/analysis.py`; error
  classifier.
- Clients that sent `parameters` or `curvature` get invalid input; both only
  ever returned `not_supported`.
