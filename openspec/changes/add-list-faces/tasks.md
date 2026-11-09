# Tasks

## 1. Live probe of the new COM reads

- [x] 1.1 Read-only live probe on a part with a through hole, a boss and a countersink (built by script, like the phase 0 bar): call once each `IFace2.GetSurface` + `IsPlane/IsCylinder/IsCone/IsSphere/IsTorus` + `CylinderParams`/`ConeParams`, `ISurface.EvaluateAtPoint`, `IFace2.FaceInSurfaceSense`, `GetLoopCount`, `IFace2.GetTessTriangles(True)` with `GetTessTriangleCount`, `IEdge.GetTwoAdjacentFaces2` with `PyIUnknown` identity matching, and `GetPersistReference3` -> `GetObjectByPersistReference3` round trip (also after a rebuild and after deleting the face's feature, checking the `swPersistReferencedObjectStates_e` status). Verify: probe output records each call's working marshalling and return layout (tessellation floats per triangle, `EvaluateAtPoint` normal slots, `ConeParams` order); findings added to `design.md` and `docs/agents/com-api-pitfalls.md`; any failed decision switched to its documented fallback and the spec amended before group 2

## 2. Pure helpers (no COM)

- [x] 2.1 `face_selection.py`: surface-type names and filter validation (`surface_type`, `min_area_mm2`, `limit`) shared by tool input, mock and real adapter; verify with unit tests in `tests/solidworks_mcp/adapters/solidworks/test_face_selection*.py`
- [x] 2.2 Convexity from outward normal and radial vector, interior point from tessellation triangles (largest-triangle centroid, `point_source`), and grouping (cylinders, planes, cones, spheres, tori with the design's tolerances); verify with unit tests including an annular face whose box centre is in the hole and two equal holes forming one group

## 3. Adapter interface and wrappers

- [x] 3.1 `base.py`: `list_faces(surface_type=None, min_area_mm2=None, limit=200)` default returning ERROR "not implemented", documenting the payload; verify with a base-adapter test
- [x] 3.2 `circuit_breaker.py` and `connection_pool.py`: pass-through `list_faces`; verify with their existing wrapper tests extended for the new method
- [x] 3.3 `mock_adapter.py`: canned 10 mm block (six planes; plus internal radius-2 cylinder and two-loop ±Z faces once a circle is sketched), filters, limit, groups, `point_source`, `mock:<n>` ids, and the same error cases (no document, not a part, invalid input); verify with mock-adapter tests

## 4. Real adapter

- [x] 4.1 `FaceInspector` in `face_selection.py` (cheap reads, filter, then tessellation point, surface parameters, convexity, edges/loops/adjacency, persistent reference) and `list_faces` in the selection mixin via `_run_clean`, with method-flag lists of exactly the members used; verify with unit tests over fake COM objects covering each surface type, a missing parameter becoming `null`, the `box_center` fallback, and filter-before-describe (expensive reads not called for filtered faces)
- [x] 4.2 Adapter-internal `resolve_face_id` declared on the base interface and implemented on the real adapter (persistent reference -> face; errors for deleted, suppressed, invalid, non-face or undecodable ids; never a different face); verify with unit tests over fake COM objects for each status
- [x] 4.3 `mock_adapter.py`: `resolve_face_id` for `mock:<n>` ids (unknown index or a hole face after the circle is gone -> error); verify with mock-adapter tests

## 5. Tool

- [x] 5.1 `list_faces` tool and `ListFacesInput` in `tools/modeling.py` (read-only hints, family tag, description per the tool-descriptions standard, opening with `Experimental: <reason>` while experimental and naming `select_face_edges` for the follow-up), `tool_hints.py` entry, `support_levels.py` as `experimental`; verify with tool tests on the mock and the description/hints/support-level suites passing (`tests/integration/test_support_levels.py`)
- [x] 5.2 Docs: `docs/user-guide/tool-catalog/modeling.md` entry, and `docs/planning/solidworks-api-coverage.md` rows for `GetFaces`, `IFace2::GetArea` and "List faces / face area" marked implemented by `list_faces`; verify `mkdocs build --strict` passes

## 6. Skill

- [x] 6.1 `skills/solidworks-mcp/SKILL.md` ("Choosing faces and edges": describe -> `list_faces` -> pick by type/size/convexity/group -> act with `point_on_face_mm` via `select_face_edges` or `add_mate`, never as an `add_fillet` `"face:x,y,z"` spec, which takes metres) and `references/selection-and-units.md` (fields, units, `point_source`, groups, disambiguating symmetric faces); verify `tests/integration/test_skill_content.py` passes (`test_every_name_in_the_skill_is_real`, `test_the_skill_sends_agents_only_to_tools_that_run`)

## 7. Live verification

- [x] 7.1 `tests/live/test_live_sw_list_faces.py`: plate with two equal through holes, a boss and a countersink -> six-plus planes, two internal cylinders in one group, external boss cylinder, a cone with the countersink's half-angle, annular faces with `loop_count: 2`; every `point_on_face_mm` round-trips through `select_face_edges`; `face_id` stable across two calls and after a rebuild, error after deleting the hole feature; selection unchanged; timing recorded on a ~100-face part. Verify: passes on SOLIDWORKS 2025 with `SOLIDWORKS_MCP_RUN_REAL_INTEGRATION=1`
- [x] 7.2 Move `list_faces` to `stable` in `support_levels.py` once 7.1 passes and remove the `Experimental:` opener from its description; verify the support-levels and tool-description suites pass
- [x] 7.3 Full mock suite, `ruff check src tests`, coverage gate, `mkdocs build --strict`; verify all pass

## Workflow follow-up

- Live demo sign-off with the user (`live-demo-signoff`) before merging.
- Archive the change after sign-off and sync the specs.
