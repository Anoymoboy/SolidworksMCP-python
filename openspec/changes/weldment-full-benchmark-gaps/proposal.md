# Proposal

## Why

On 2026-11-14 the full 26-question weldment benchmark was worked through with the
weldment tools, and every answer was confirmed in SOLIDWORKS. Several
answers still needed a workaround: a hand calculation, a standalone COM
script, or a library profile saved by hand with its origin moved. The gaps:

| Benchmark question | Gap | Workaround used |
|---|---|---|
| Q9: three-member miter with a 3 mm gap | `miter_corner` has no gap | extra plane cuts 1.5 mm off each bisector |
| Q9: the rails were already mitred by the group's corner treatment | `miter_corner` refuses: "no flat end face square to its segment" | rebuilt the group with `corner_treatment: none` |
| Q11: a 45° diagonal butted 4 mm off two rails | no way to extend a member up to a face (End Trim refused); plane cuts left 746 mm³ of notches | redrew the path line 30 mm longer at each end |
| Q21: "using the Automatic option, organize the bodies into cut list folders" | `manage_cut_list` says "no cut list" when the Solid Bodies folder has no folders yet, so `automatic: true` can never create one | a standalone COM script called `SetAutomaticCutList` |
| Q22: read the cut list | `get_cut_list_properties` said "no cut list" on the same part while `manage_cut_list` listed 9 folders | read the drawing's cut list table instead |
| Q17, Q19: "align the pierce point of one of the shorter sides" / profile sitting on one side of its path | members can only be pierced at the profile's origin | saved copies of WLDM1C and WLDM2C with the origin moved |
| Q17: rotate a member just added | `edit_structural_member`: "Property '<unknown>.Groups' can not be set" | deleted and re-added the member |
| Q22: an isometric view on the drawing | `create_drawing_view` with `view_type: isometric` placed `*Front` | none needed (the table was the same) |

## What Changes

Changed tools:
- `miter_corner` gains `gap_mm` (default 0): the total gap between each pair
  of mitred faces, each face set back `gap_mm / 2` from the bisecting plane,
  as SOLIDWORKS' "gap within group" does. Members whose ends were already
  cut at an angle (for example by a group's corner treatment) are squared
  off and then extended, instead of being refused.
- `trim_members_to_plane` gains `extend` (default false) and `gap_mm`
  (default 0). With `extend`, a member whose end stops short of the plane is
  first extended past it, so the cut leaves a full flush end with no
  notches. `gap_mm` moves the cut back from the plane, away from the kept
  side's boundary. This is the T-joint End Trim the benchmark needs; the
  `trim_extend_members` refusal message points to it.
- `manage_cut_list` works on a weldment that has a Solid Bodies folder but
  no cut list folders yet: `automatic: true` creates them. With no folders
  and no `automatic`, it reports an empty list and says how to create one.
- `get_cut_list_properties` finds the cut list folders the same way
  `manage_cut_list` does, so both tools agree on the same part.
- `add_structural_member` and `edit_structural_member` gain a member-level
  `pierce_point` (SOLIDWORKS keeps one pierce point per member feature): `center` (default, today's behaviour), one of the eight
  named points of the profile's outline box (`top_mid`, `bottom_mid`,
  `left_mid`, `right_mid`, `top_left`, `top_right`, `bottom_left`,
  `bottom_right`), or `[u, v]` in mm in the profile sketch.
  `get_structural_member` reads it back.
- `edit_structural_member` no longer fails on member features whose groups
  cannot be written back as a whole; it commits the groups as edited in
  place, and reports a clear error only when that fails too.
- `create_drawing_view` / `add_drawing_view` honour `view_type` when
  `orientation` is not given. Today the tool schema's default
  `orientation: "front"` always wins.

Docs and skill:
- The skill's weldment and benchmark sections use the new options and drop the
  workarounds (offset profile copies, redrawn path lines, extra gap cuts,
  hand calculations).
- `docs/agents/com-api-pitfalls.md`, the skill's weldment section
  (`skills/solidworks-mcp/SKILL.md`) and `references/errors-and-limits.md`
  record what the probes find (`LocateProfilePoint`, `ISetGroups`).

Out of scope: editing or splitting lines of an existing sketch (Q25 and Q26
were solved with a new 3D sketch).

## Capabilities

### New Capabilities

- `tools/drawing-view-placement`: which orientation a placed drawing view
  gets from `orientation` and `view_type`.

### Modified Capabilities

- `tools/weldments`: cut list folders, plane trims, mitred corners,
  structural member pierce points and editing.

## Impact

- GitHub issue: none filed; the gaps come from the 2026-11-14 benchmark run.
- Code: `adapters/solidworks/weldment_corners.py`, `weldments.py`,
  `weldment_cut_lists.py`, `documentation.py`, `io.py`; the signatures in
  `adapters/base.py`; the mocks in `adapters/mock_weldments.py` (and
  `mock_adapter.py` for `get_cut_list_properties`); the schemas in
  `tools/weldments.py` and `tools/drawing.py` (the `orientation` default
  at line 45).
- COM risk: this change touches real-adapter COM code. Every new call runs
  inside `_handle_com_operation` on the connect thread, and zero-argument
  SOLIDWORKS methods are flagged through `sw_type_info` (late binding), as
  CLAUDE.md requires. The mocks mirror each new option.
- Tests: unit tests beside each module; live tests in `tests/live/` for each
  new option, replaying the benchmark questions with known answers (Q9 649.24 g,
  Q11 16209.73 g, Q17 centre of mass, Q19 3016.65 g, Q21 4 bodies, Q22
  533.4).
- Docs: tool reference pages, skill references, `docs/agents/com-api-pitfalls.md`.
- No breaking changes: every new field defaults to today's behaviour.
