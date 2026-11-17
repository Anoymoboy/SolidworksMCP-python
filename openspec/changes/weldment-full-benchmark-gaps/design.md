# Design

## Context

The weldment tools were built in `add-weldments` and extended in
`weldment-benchmark-gaps` (both archived 2026-11-13). Running the full 26-question
weldment benchmark on 2026-11-14 found the gaps listed in the proposal. Every
benchmark answer is known and was confirmed in SOLIDWORKS 2025, so each fix has a
measured target. The working files are in
`C:\Users\user\Documents\SolidWorks\weldment benchmark` (B_Q11, C_frame, D3_Q17 to
D3_Q19, E_Q21, E_Q22, F_Q24 to F_Q26).

Constraints from CLAUDE.md: COM stays behind the adapter and on the connect
thread; tools raise the boundary's exceptions rather than building error
dicts; tests mirror `src/`; coverage stays honest.

## Goals / Non-Goals

**Goals:**
- Each benchmark workaround becomes one tool call with a documented option.
- Every option defaults to today's behaviour.
- Each fix has a live test reproducing the benchmark answer.

**Non-Goals:**
- Editing or splitting existing sketch lines.
- SOLIDWORKS' native "trim order" for corner treatments (not in the classic
  API, per `weldment-benchmark-gaps`).
- Restoring cut list folder descriptions such as "Hardware" that a part
  never had.

## Decisions

### D1: The miter gap is a plane offset, applied in the same cut

`miter_corner` already cuts each member with the bisecting plane through the
corner. With `gap_mm`, the plane for member `a` of pair (a, b) passes
through `corner + (gap_mm / 2) · n̂` instead of `corner`, where `n̂` is the
bisector normal pointing to `a`'s kept side; `b` gets the mirrored offset.
So the gap costs no extra features. It matches SOLIDWORKS' "gap within
group": verified on benchmark Q9, where the extra cuts removed exactly
408 × 1.5√2 per plane and the leg came out at 240,457.50 mm³, the hand
calculation to 0.01 mm³.

Rejected: a separate offset cut after the miter (what the benchmark workaround
did). It doubles the features for no gain.

### D2: Pre-mitred ends are squared off, then extended

Today `_wc_end_face` requires a flat end face square to the segment. When
there is none, the tool will:
1. find the member's end region: the faces whose vertices lie within the
   profile's half-diagonal of the corner;
2. take the vertex farthest from the corner along the member's axis,
   `t_max` (measured from the corner, inward);
3. cut the member square at `corner − (t_max + 0.01 mm) · d̂` (keeping the
   far side), which leaves a square end face;
4. continue as today: Move Face that face to the corner, then the miter
   cuts.

This rebuilds exactly the prism the group miter had removed, so the result
equals building the corner from square ends. Rejected: editing the group to
`corner_treatment: none` behind the user's back; it changes every other
corner in the group.

### D3: T-joint End Trim lives in `trim_members_to_plane` as `extend`

`trim_extend_members`' End Trim never changed a member through the API
(`weldment-benchmark-gaps` D4), and Trim/Extend with a body boundary extended the
wrong member in the Q11 attempt. A member meeting a face at a T is a plane
trim of a member that may be too short. With `extend: true`, for each chosen
member:
1. find its end face nearest the plane (a planar face whose normal is the
   member's axis direction, as `_wc_end_face` does; after D2 squaring if
   the end is angled);
2. Move Face it outward by the largest distance from that face's vertices
   to the cut plane, measured along the axis, plus 1 mm;
3. cut at the plane (offset by `gap_mm`), as today.

The member's axis is the end face's normal, so no sketch segment is needed.
A member whose axis is parallel to the plane is an invalid input. Q11 sets
the target: 440,012.8 mm³ for the short diagonal, total 16209.73 g. The
`trim_extend_members` `end_trim` refusal message points to this option.

### D4: One cut list folder walker, and an empty cut list is not "no cut list"

`get_cut_list_properties` walks the tree with `_get_attr_or_call(model,
"FirstFeature")` inside `_attempt`. On the Q22 part this returned nothing
after a `save_as`, and the tool raised "no cut list" in 0.02 s, while
`manage_cut_list` (which flags `FirstFeature` as a method) found 9 folders.
Both tools will use `_cl_folders` (moved beside `_read_cut_list` so both
mixins can reach it), which flags the method.

**Probed 2026-11-15 (`spikes/weldments/probe_benchmark_cut_list.py`):** on a
fresh open of E_Q21 both tools found the 9 folders, and on E.SLDPRT both
said "no cut list". The Q22 disagreement did not reproduce, so the shared
walker is a consistency fix.

`_cl_folders` will return the Solid Bodies folder and its folders, possibly
none. Every part has a Solid Bodies folder, so it raises "no cut list" only
when the part is neither a weldment (`IsWeldment`) nor sheet metal and has
no folders.
`manage_cut_list` applies `automatic` / `automatic_update` before reading
folders, then updates the cut list and walks it again. Q21 is the target:
after `automatic: true` on E.SLDPRT the X-brace folder has 4 bodies.

### D5: Pierce point through `LocateProfilePoint` on the member feature

**Probed 2026-11-15 (`spikes/weldments/probe_benchmark_pierce.py`), D3 part:**
- `IStructuralMemberFeatureData.LocateProfilePoint` holds an `ISketchPoint`
  of the member's own profile sketch (the `ProfileFeature` sub-feature),
  at (0, 0) when unset. Each group's `LocateProfilePoint` is `None`, so the
  pierce point belongs to the whole member feature, not to a group.
- Setting it to the corner point (−23, −36) and calling `ModifyDefinition`
  moved a WLDM1C leg 42.72 mm (√(23² + 36²)).
- The profile sketch has only the outline's vertices and the origin. A
  midpoint is added by selecting the sketch, `EditSketch`, and
  `CreatePoint` with `SketchManager.AddToDB = True`. Without `AddToDB` the
  point snapped to (0, −33). Pointing `LocateProfilePoint` at the new
  (0, −36) moved the leg 36.00 mm.

So `pierce_point` is a member-level option: `add_structural_member`
builds the member at the centre, then (when `pierce_point` is not `center`)
adds the point to the profile sketch if it is not already a vertex and sets
`LocateProfilePoint`. `edit_structural_member` does the same.
`get_structural_member` reads the point back.

The fallback below was not needed.

### D5 (superseded): profile copy as fallback

`IStructuralMemberGroup` and `IStructuralMemberFeatureData` both have a
`LocateProfilePoint` property (SOLIDWORKS 2025 type library). It is believed
to take a sketch point of the profile, as the "Locate Profile" step in the
PropertyManager does. The first task probes it on the D3 part:
- what it holds when unset;
- what object it accepts (an `ISketchPoint` of the library profile part, or
  a point of the member's temporary profile sketch);
- whether the member moves.

If the probe shows it works, `pierce_point` resolves the named point or
`[u, v]` to a profile sketch point and sets it.

If it does not work, the fallback is what the benchmark workaround did, made
automatic. The tool:
1. opens the library profile;
2. copies its sketch shifted so the chosen point is at the origin;
3. saves it beside the original as `<size> @<point>.sldlfp` and closes it;
4. builds the group with that size.

The copy is reused when it already exists. The cut list DESCRIPTION is
copied from the original so the cut list is unchanged.

Named points come from the profile outline's bounding box in the profile
sketch's own axes: `bottom_mid` is (centre u, min v). That is the midpoint
of a short side for WLDM1C, as Q17 needs.

### D6: `edit_structural_member` falls back to `ISetGroups`

The Q17 failure was `data.Groups = _dispatch_array(com_groups)` on a feature
made by `add_structural_member` with `align_with_segment`. The group objects
are live references, so their properties may already be set. The write may
be refused because `Groups` is read-only for that feature's data object in
late binding. The fix:
1. try `data.Groups = ...`;
2. on failure, `data.ISetGroups(len, array)`;
3. on failure, if the group objects were edited in place, try
   `ModifyDefinition` without writing `Groups`;
4. if that fails too, return an operation error naming the step that
   failed.

**Probed 2026-11-15 (`spikes/weldments/probe_benchmark_member_edit.py`), D3
part:**
- `data.Groups = ...` raised "Property '<unknown>.Groups' can not be set"
  on a member just added there (the Q17 failure).
- `ISetGroups(count, array)` raised "Invalid number of parameters".
- Editing the live group objects and calling `ModifyDefinition` without
  writing `Groups` succeeded: the angles read back 180 and the legs moved
  72 mm.

So the fallback is step 3: on a refused `Groups` write, commit the in-place
edits. `ISetGroups` is not used.

### D7: View orientation: `orientation`, else `view_type`, else front

The tool schema's `orientation` default of `"front"` means `_place_view`
always sees an orientation, so `view_type: "isometric"` is ignored. The
schema default becomes `None`. `_place_view` reads `orientation`, then
`view_type` if it names an orientation in `_NAMED_VIEWS` (io.py), then
front. A `view_type` like `orthographic` that names no orientation falls
through to front, as today.

## Risks / Trade-offs

- `LocateProfilePoint` may be unusable through late binding. → The D5
  fallback writes library files. It writes beside the original profile,
  never over it, and is covered by the same live test.
- Squaring off a pre-mitred end (D2) cuts away material and then rebuilds
  it. If a member's end was cut by something other than a straight miter
  (for example a curved cope), the rebuild is still a straight prism.
  → The squaring cut is placed past the farthest end vertex, so it only
  removes the end region. The result is documented as "as if the end had
  been square".
- Extending to a plane (D3) on a member whose far end is also near the plane
  could extend the wrong end. → The end chosen is the one whose face centre
  is nearest the plane. A member with both ends equidistant is refused.
- The cut list change makes `manage_cut_list` succeed with `folders: []`
  where it used to fail. → Only for parts that have a Solid Bodies folder;
  parts without one still fail as before.

## Migration Plan

None. All options are additive, with defaults equal to today's behaviour.

## Open Questions

- D5: does `LocateProfilePoint` accept a point, and which object? Answered
  by task 1.2 before building the option.
- D6: which of the three write paths succeeds on the Q17 feature? Answered
  by task 1.3.
