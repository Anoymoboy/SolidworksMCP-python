# Design

## Probe Findings

Measured on SOLIDWORKS 2025, 2026-12-06:

- `spikes/sketch_edits/probe_3point_arc.py`: `Create3PointArc(-0.02, 0, 0,
  0.02, 0, 0, 0, 0.02, 0)` (start, end, through) made a half circle,
  radius 0.02, 62.832 mm long. Three points on one line returned an object
  but added no segment.
- `spikes/features/probe_dome.py`: `IModelDoc2.InsertDome(0.01, False,
  False)` with a cylinder's end face selected (as an entity or by
  `SelectByID2`), elliptic or reversed, returned None, added no feature
  and left the volume unchanged. `IFeatureManager` has no `InsertDome`,
  and `swFeatureNameID_e` has no dome for `CreateDefinition`.

## Decisions

### D1. Geometry worked out here

The circle through the three points, the sweep from start to end through
the middle point, and the arc's length are computed before the call;
points on one line are refused before SOLIDWORKS is asked.

### D2. Read back

The new segment's length must match the hand length (0.01 mm).

### D3. Dome

No tool: the coverage map and pitfalls record that the dome has no API
route that builds anything on 2025.
