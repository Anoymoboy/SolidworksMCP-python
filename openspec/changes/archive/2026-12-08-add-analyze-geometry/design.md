## Context

The probe (`spikes/geometry/probe_draft.py`) showed `IFace2.GetTessNorms`
gives outward normals per tessellation vertex, so one read per face gives a
face's whole normal range: one value on a plane, dozens on a cone.

## Goals / Non-Goals

**Goals:** a draft report SolidWorks' Draft Analysis would agree with, and a
wall thickness per face, on parts.

**Non-Goals:** curvature, undercut detection along hidden lines, thickness
over the whole face (one point per face), assemblies.

## Decisions

- Normals from the tessellation, not `ISurface.EvaluateAtPoint`: the
  tessellation normals already point out of the body; the surface normal
  needs the face sense, which the probe got backwards.
- One mixin over a face sampler and `cast_rays`, so the mock (a 40 x 30 x
  20 mm block, the same as its `cast_rays`) runs the same analysis code.
- Thickness rays start 0.001 mm inside the face at the largest
  tessellation triangle's centroid moved onto the face: on a hole the raw
  centroid is in the void.

## Risks / Trade-offs

- One sample point per face -> a tapering wall reads at that point only;
  the tool says so.
- The tessellation is coarse -> draft angles carry its rounding (5.000 on
  planes and the probe cone).
