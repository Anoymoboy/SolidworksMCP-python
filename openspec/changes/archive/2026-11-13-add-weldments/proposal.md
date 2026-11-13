# Proposal

## Why

The server has no weldment tools. An agent cannot draw a 3D sketch, turn
it into structural members, trim or cap them, add gussets, or manage the
cut list. `get_cut_list_properties` can read a weldment's cut list, but
nothing can build a weldment for it to read. Weldments are the second
benchmark-backed topic area after sheet metal (weldment benchmark), and the user
listed twelve skills the server must cover:

| # | Skill | Phase |
|---|---|---|
| 1 | Weldment profile creation | 4 |
| 2 | Placing the profile in the weldment profile library | 4 |
| 3 | Basic and advanced weldment part creation | 1 (basic), 4 (advanced) |
| 4 | Weldment corner modification | 1 (miter), 2 (butt), 3 (per corner) |
| 5 | Gaps at corners and segment intersections | 1 |
| 6 | End caps | 2 |
| 7 | Gussets | 2 |
| 8 | Weldment part modification | 3 |
| 9 | Trim/Extend | 2 |
| 10 | 3D sketch creation | 1 |
| 11 | Cut list folder management in the part | 5 |
| 12 | Cut list table in the weldment drawing | 5 |

No GitHub issue. A spike (`spikes/weldments/`, SOLIDWORKS 2025, late
binding) built a 3D-sketched frame and its structural member on the first
attempt. The findings are in design.md (D1-D5).

## What Changes

New MCP tools, units mm and degrees, delivered in phases (one PR each,
demoed and merged before the next):

**Phase 1: frame basics**
- `create_3d_sketch`: open a 3D sketch on the active part; returns its name.
  `exit_sketch` closes it, as it does a 2D sketch.
- `add_3d_line`: a line between two [x, y, z] points in the open 3D sketch.
  Returns the SOLIDWORKS segment name (`Line1`), which `add_structural_member`
  takes.
- `list_weldment_profiles`: the weldment profile library on this machine.
  Lists its standards, each standard's profile types, and each type's sizes.
- `add_structural_member`: structural members along segments of a 2D or 3D
  sketch. Takes a profile (standard, type and size) and one or more groups
  of segment names. Each group can set its corner treatment (`none` or
  `miter`), the gap within the group and to other groups,
  and a profile rotation. The Weldment feature is added first when
  the part has none. Returns the feature, body count, volume and each cut
  list folder's member length.

**Phase 2: Trim/Extend, end caps, gussets**
- `trim_extend_members` (including butt corners: end-butt 1/2, which the
  member feature ignores), `add_end_cap`, `add_gusset`.

**Phase 3: modification**
- `edit_structural_member` (profile and size, corner treatment, gaps,
  rotation), plus a per-corner override if the probe finds a route.

**Phase 4: custom profiles, advanced parts**
- `create_weldment_profile`: save a profile sketch as a `.sldlfp` in the
  library under `<standard>/<type>`, so `add_structural_member` and
  `list_weldment_profiles` find it. Advanced parts: several member
  features, custom profiles, and plate bodies in one weldment.

**Phase 5: cut lists**
- `manage_cut_list` (update, auto-update, rename a folder, set a folder
  property, exclude a body), `insert_weldment_cut_list` (cut list table on
  a drawing view).

Every tool goes through every adapter layer (base, circuit breaker,
connection pool, mock, real), the tool error boundary, support levels,
hints, the docs catalog and the usage skill.

Out of scope: weld beads and fillet beads; structural system (the 2019+
member type).

No breaking changes.

## Capabilities

### New Capabilities
- `tools/weldments`: building and inspecting weldment parts.

### Modified Capabilities
- `agents/usage-skill`: a weldments section.

## Impact

- **Touches COM/adapter code**: new base-adapter methods, circuit-breaker
  and pool pass-throughs, mock adapter, and a new real-adapter mixin
  `adapters/solidworks/weldments.py`. New COM members:
  `IModelDoc2.Insert3DSketch2`, `IFeatureManager.InsertWeldmentFeature`,
  `CreateStructuralMemberGroup`, `InsertStructuralWeldment5`,
  `ISldWorks.GetConfigurationNames`, `GetUserPreferenceStringValue(29)`,
  and later `InsertWeldmentTrimFeature2`, `InsertEndCapFeature3`,
  `InsertGussetFeature3`, `IView.InsertWeldmentTable`. All of them run on
  the connect thread via `_handle_com_operation`, late bound and
  method-flagged.
- Tool module: new `tools/weldments.py`; `support_levels.py`,
  `tool_hints.py`.
- Docs: `docs/user-guide/tool-catalog/weldments.md`, coverage rows,
  `docs/agents/com-api-pitfalls.md`.
- Tests beside each module and `tests/live/test_live_sw_weldments.py`.
- No new dependencies.
