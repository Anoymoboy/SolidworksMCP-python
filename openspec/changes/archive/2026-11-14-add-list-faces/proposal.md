# Proposal

## Why

Agents can only pick a face today by a point on it, the furthest flat face
facing a direction, or a reference plane. That works for blocks, but not for
how people describe real parts: "the two bolt holes", "the annular end face
of the tube", "the inside of the bore". There is no way to *see* the faces a
part has, so an agent guesses coordinates, and a wrong face gives a
confident wrong result. The upcoming Simulation tools (fixtures and loads on
faces, see `spikes/simulation/FINDINGS.md`) make this worse: a fixture on
the wrong face still solves and returns a plausible number. Fillets, mates
and drawings have the same need today.

No GitHub issue; this is phase 1 of the simulation roadmap in this fork.

## What Changes

- New read-only MCP tool `list_faces`: lists the faces of the active part's
  solid bodies with their geometry, so an agent can identify a face from a
  description before acting on it. Per face:
  - surface type (`plane`, `cylinder`, `cone`, `sphere`, `torus`, `other`);
  - area, bounding box, and a point guaranteed to lie *inside* the face, in
    mm: usable directly as the `point` of `select_face_edges` and as the face
    point of `add_mate` (`face_a`/`face_b`, mm). Fillets and chamfers on a
    listed face go through `select_face_edges` with that point, then
    `add_fillet`/`add_chamfer` with empty `edge_names` - their own
    `"face:x,y,z"` spec takes metres, so the point is not passed to it;
  - the outward normal for planes; axis, radius and whether the face is
    internal (a hole or bore) or external (a boss or shaft) for cylinders;
    the equivalent parameters for cones, spheres and tori;
  - loop and edge counts (an annular face has two loops), and the indices
    of adjacent faces;
  - a `face_id` that stays valid across calls and rebuilds, for tools that
    act on faces (the Simulation tools in phase 2).
- Filters (`surface_type`, `min_area_mm2`) and a `limit` so large parts
  stay readable, plus `groups` that collect faces of the same kind and size
  (for example "2 internal cylinders, radius 4 mm, axis +Y").
- Adapter method `list_faces` on every layer (base, circuit breaker,
  connection pool, mock, real) and an internal `resolve_face_id` on the real
  and mock adapters, so later tools can turn a `face_id` back into a face.
- The usage skill gains guidance: describe → `list_faces` → pick by geometry
  → act, instead of guessing coordinates.

No breaking changes: existing tools and payloads are untouched.

## Capabilities

### New Capabilities
- `tools/face-inspection`: reading the faces of the active part and their
  geometry (`list_faces`), and the stable face identifier other tools accept.

### Modified Capabilities
- `agents/usage-skill`: the skill's "choosing planes, faces and edges"
  coverage adds identifying a face by its geometry with `list_faces`.

## Impact

- **Touches COM/adapter code**: a new method on the base adapter interface,
  the circuit-breaker and connection-pool wrappers, the mock adapter, and the
  real adapter (`adapters/solidworks/face_selection.py` and the selection
  mixin). New COM members are read (`IFace2.GetSurface`, `ISurface` type and
  parameter queries, `IFace2.FaceInSurfaceSense`, `GetLoopCount`,
  `IFace2.GetTessTriangles(NoConversion)`, `ISurface.EvaluateAtPoint`,
  `IEdge.GetTwoAdjacentFaces2`,
  `IModelDocExtension.GetPersistReference3` / `GetObjectByPersistReference3`),
  all on the connect thread through `_handle_com_operation`, all
  method-flagged. Persistent references are byte arrays, a known marshalling
  risk (FINDINGS.md); the design verifies them live before relying on them.
- Tool module: `tools/modeling.py` (beside `select_face_edges`), plus
  `support_levels.py` and `tool_hints.py`.
- Skill: `skills/solidworks-mcp/SKILL.md` and
  `references/selection-and-units.md`.
- Docs: `docs/user-guide/tool-catalog/modeling.md`, and
  `docs/planning/solidworks-api-coverage.md`, whose Geometry/Topology rows
  for `GetFaces` and `IFace2::GetArea` (and the "List faces / face area"
  row) still say *Missing*.
- Tests: unit tests beside each module, mock-adapter tests, and a live test
  in `tests/live/`.
- No new dependencies. Read-only: the tool never changes the model or the
  selection.
