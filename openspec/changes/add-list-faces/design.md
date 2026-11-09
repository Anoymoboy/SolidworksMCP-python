# Design

## Context

Face access already exists for `select_face_edges` in
`adapters/solidworks/face_selection.py`: `FaceEdgeSelector.faces()` walks
`GetBodies2 -> GetFaces` and records normal, box and area per face
(`FaceInfo`), with pure helpers kept free of COM so they unit-test without
SolidWorks. The COM rules that apply here are recorded in CLAUDE.md and
`docs/agents/com-api-pitfalls.md` #24: every `IBody2`/`IFace2`/`ISurface`/
`IEdge` dispatch must be method-flagged with exactly the members used
(flagging a whole interface costs ~27 ms per dispatch), `IFace2.Normal` is
`[0,0,0]` for non-planar faces, `GetClosestPointOn` returns the point in its
first three values, and all COM work runs on the connect thread through
`_handle_com_operation`. Phase 0 (`spikes/simulation/FINDINGS.md`) added:
ByRef outs need `VARIANT(VT_BYREF|...)`, and arrays passed in need explicit
VARIANT types.

### Live findings (task 1.1, SOLIDWORKS 2025 33.5.0)

Probed on a plate with two holes, a boss and a countersink
(`spikes/list_faces/`); full detail in `com-api-pitfalls.md` #36. Every
decision below held; one sign was the opposite of the API help.

- Surface type: correct for all 11 faces. `CylinderParams` =
  `[axis point, axis, radius]`, `ConeParams` = `[axis point, axis, radius,
  half-angle rad]` (metres).
- `GetTessTriangles(True)`: 9 doubles per triangle; largest-triangle
  centroid projected with `GetClosestPointOn` is on the face (<= 0.03 mm
  correction) - Decision 3 holds, no fallback needed on this part.
- `EvaluateAtPoint` returns 11 doubles, normal in `[0:3]`. Outward normal =
  `-n` when `FaceInSurfaceSense()` is true (opposite of the help); verified
  against `IFace2.Normal` on 7 planes and on both holes and the boss -
  Decision 4 holds with that sign.
- `GetTwoAdjacentFaces2` + `_oleobj_ ==` identity matching works - Decision 5
  holds. Face dispatches go stale after `ForceRebuild3`; fetch faces in the
  same operation that reads them.
- Persistent references: 389-byte `memoryview`, identical across calls and
  rebuilds, distinct per face; resolve back to the same face. A deleted face
  and arbitrary bytes both give status 1 (`Invalid`) and `None` (not 4
  `Deleted`) - Decision 6 holds; the resolver treats any non-zero status or
  `None` as "no longer exists or not from this part".

## Goals / Non-Goals

**Goals:**
- One read that gives an agent enough geometry to tell faces apart by
  description, with ids and points that later calls can use.
- Reuse `FaceInfo`/`FaceEdgeSelector` rather than a second face walker.
- Keep cost proportional to what is returned (filters before expensive
  reads).

**Non-Goals:**
- Assemblies and component faces (the selector already has
  `component_faces`; a `component` input can follow when a tool needs it).
- Listing edges or vertices (`select_face_edges` and
  `get_selected_entities` already describe edges).
- Any tool that *accepts* `face_id` - that is phase 2 (Simulation). This
  change only produces ids and the adapter-internal resolver.
- Surface bodies and sheet-metal-specific faces.

## Decisions

### 1. Extend `face_selection.py`, add the method to the selection mixin
A `FaceInspector` beside `FaceEdgeSelector` reuses its body/face walk and
adds the per-face reads. The adapter method lives in
`SolidWorksSelectionMixin` next to `select_face_edges` and runs through
`_run_clean` (so errors read as plain sentences). Pure helpers - grouping,
convexity from vectors, interior-point choice from triangles, filter
validation - are module functions with no COM, unit-tested directly.
*Alternative:* a new module. Rejected: it would duplicate the walk and the
flag lists, and the two tools must agree on what "the face at this point" is.

### 2. Surface type and parameters from `ISurface`
`IFace2.GetSurface()` then `IsPlane/IsCylinder/IsCone/IsSphere/IsTorus` (all
method-flagged) classify the face; parameters come from the matching
property (`CylinderParams`, `ConeParams`, `SphereParams`, `TorusParams`),
converted to mm and unit vectors. Cones are reported as `ConeParams` gives
them - a point on the axis, the axis, the radius at that point and the
half-angle - rather than an apex, which would have to be derived and is
undefined for a near-zero half-angle. Plane `normal` keeps using
`IFace2.Normal`, which `select_face_edges` already treats as outward and
which is live-proven. Anything else (B-spline, offset, extrusion surfaces)
is `other`. A parameter that cannot be read is `null` (spec: never guessed).

### 3. Interior point from the face's tessellation
`point_on_face_mm` is the centroid of the face's largest tessellation
triangle - from `IFace2.GetTessTriangles(NoConversion=True)` (the member is
`GetTessTriangles`, confirmed in `sldworks.tlb`; `GetTessTriangleCount`
sizes it; the returned layout, expected as nine floats per triangle in
metres, is confirmed by the live probe) - projected back onto the face with
`GetClosestPointOn` (a centroid
of a curved face's triangle sits slightly off the surface; projection puts
it within `select_face_edges`' 0.01 mm on-face tolerance). The largest
triangle keeps the point away from edges and is always on material, unlike
the box centre, which for an annular face is the middle of the hole.
*Alternatives:* box centre projected with `GetClosestPointOn` (lands on the
hole's rim edge, ambiguous between faces); UV-midpoint evaluation (lands in
the hole for trimmed surfaces). Fallback when tessellation is unavailable:
the projected box centre, marked by `point_source: "box_center"` (otherwise
`"tessellation"`) so the caller can tell that the interior guarantee does not
hold for that face (spec: "The reported point lies inside its face").

### 4. Convexity from the outward normal at that point
At `point_on_face_mm`, the surface normal comes from
`ISurface.EvaluateAtPoint` (`[0:3]`), negated when
`IFace2.FaceInSurfaceSense()` is **true** (measured live, see "Live
findings"), giving the outward (away from material) normal. Its dot product with
the radial vector from the axis decides: positive -> `external`, negative ->
`internal`. The decision is a pure function of the two vectors.
*Alternative:* probe a point just outside the surface and ask whether it is
inside the body. Rejected for phase 1: an extra COM call per face and more
tolerance handling. If `EvaluateAtPoint` proves unreliable live, convexity
is `null` (allowed by the spec) rather than guessed.

### 5. Adjacency by COM identity, collected per edge
For each returned face, `GetEdges()` then `IEdge.GetTwoAdjacentFaces2()`
gives the two faces of each edge. The neighbour is matched to a returned
face by COM identity (pywin32 compares `PyIUnknown` objects by their
`IUnknown` pointer). Neighbours that were filtered out are dropped (spec:
indices refer only to returned faces). `edge_count` and `loop_count`
(`GetLoopCount`) come from the same walk.
*Alternative:* matching by geometric fingerprint (box + area). Kept only as
the fallback if identity comparison fails live.

### 6. `face_id` = persistent reference, base64url encoded
`IModelDocExtension.GetPersistReference3(face)` returns a byte array that
SolidWorks itself resolves across sessions and rebuilds;
`GetObjectByPersistReference3(bytes, status)` resolves it. The id is
`"pr1:" + base64url(bytes)` (the prefix versions the format). The byte array
goes back in as `VARIANT(VT_ARRAY | VT_UI1, ...)` and the status as a ByRef
`VT_I4`, per the phase 0 marshalling rules. The resolver returns an error
for a deleted or suppressed face, a non-face object, or no object, and never
falls back to a different face. Ids are opaque to callers; the spec does not
promise their contents.
*Alternatives:* the face index (changes whenever geometry changes - the
reason this exists); a geometric fingerprint (cannot tell symmetric faces
apart, and moves on any edit); `IEntity` safe entities (in-session only).

### 7. Filter early, describe late
Per face, the cheap reads (surface type, area, box) run first; the filters
and `limit` apply; only then do the expensive reads (tessellation, surface
evaluation, edges, adjacency, persistent reference) run, for returned faces
only. `face_count` counts filter matches before `limit`.

### 8. Groups are computed in Python
After description, a pure function groups faces: cylinders by (radius
within 0.001 mm, convexity, axis parallel within |cos| >= 0.999); planes by
(normal within the same tolerance, area within 0.1 %); cones, spheres and
tori by their radii. Only groups of two or more are reported, each with a
`description` such as "2 internal cylinders, radius 4 mm, axis [0, 1, 0]".

### 9. Mock adapter mirrors the existing canned block
The mock's `select_face_edges` already models a 10 mm block whose ±Z faces
gain a 2 mm hole once a circle is sketched. `list_faces` returns the same
part: six planes, plus an internal cylinder (radius 2 mm, axis Z) with the
±Z faces at `loop_count: 2` once a circle exists. Ids are `mock:<n>`.

### 10. Support level starts at experimental
The tool registers as `experimental` and moves to `stable` in the same
change once its live test passes on this machine (SOLIDWORKS 2025), as the
support-levels table requires.

## Risks / Trade-offs

- [Persistent-reference byte arrays may not marshal through late binding]
  -> First implementation task is a live probe of `GetPersistReference3` /
  `GetObjectByPersistReference3` round-tripping on the phase 0 bar; if it
  fails, record it in the pitfalls doc and fall back to an in-session id,
  amending the `face_id` requirement before continuing.
- [Return layouts of `ISurface.EvaluateAtPoint`, `IFace2.GetTessTriangles`
  and the `*Params` properties differ from the documented ones] -> member
  names and arguments are confirmed against `sldworks.tlb` (audit); the live
  probe calls each once to confirm what comes back; fallbacks are defined
  for each (Decisions 3-5).
- [Slow on large parts: each dispatch needs flagging] -> filters before
  expensive reads, default `limit` 200, flag only the members used; the
  live test records timing for a ~100-face part.
- [Symmetric faces look identical in the listing] -> that is why groups and
  `point_on_face_mm`/`face_id` exist; the skill tells the agent to
  disambiguate by position when a group has more members than it needs.
- [Developed and live-tested on SOLIDWORKS 2025 only; upstream targets 2026]
  -> note it in the live test's evidence; no version-specific code paths.
