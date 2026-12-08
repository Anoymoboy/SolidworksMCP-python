# Design

## Probe Findings

Measured on SOLIDWORKS 2025, 2026-12-07 (`spikes/geometry/probe_rays.py`):
a 40 x 30 x 20 mm block (x 0..40, y 0..30, z 0..20).

- `IModelDocExtension.RayIntersections(bodies, points, vectors, options,
  hit_radius, offset, high_precision)` takes the bodies as a
  `VT_ARRAY | VT_DISPATCH` and the points and directions as flat
  `VT_ARRAY | VT_R8` (metres) and returns the hit count; the hits are read
  from `IModelDoc2.GetRayIntersectionsPoints` and
  `GetRayIntersectionsTopology`.
- Each hit is `[body, ray, type, x, y, z]`; option 1 appends the face's
  outward normal. Option 2 fills the topology with the hit faces. Option 4
  adds 16 (entering material) or 32 (leaving it) to the type, 1 being a
  face hit.
- Every hit along a ray comes back, nearest first: down through the block,
  z 20 (entering, normal +z) then z 0 (leaving, normal -z). A ray starting
  inside the block gave one hit, leaving. A ray past the block gave none.
- The hit radius, offset and high-precision flag changed nothing on the
  block.

## Decisions

### D1. Every option, hits sorted by distance

The tool always asks for normals, faces and entry/exit (options 7) and
sorts each ray's hits by their distance along the ray (computed from the
point), so the reply does not rely on the order SOLIDWORKS gives.

### D2. Material length and inside

Hits pair up as entering → leaving; the reply sums those lengths as
`material_mm`. A first hit that leaves material means the origin was
inside (`starts_inside`), and the length from the origin to it counts.

### D3. Parts only

The rays go at the active part's visible solid bodies. Assemblies hold
their bodies in components with their own transforms; they are refused.
