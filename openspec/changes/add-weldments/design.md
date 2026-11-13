# Design

Spike evidence: `spikes/weldments/spike_weldment.py`,
`probe_frame_options.py`, `probe_corner_types.py` (SOLIDWORKS 2025 SP,
late binding, 2026-11-13). Test frame: a 500 x 300 mm rectangle at z = 0
plus a 400 mm leg up from (0, 0, 0), in ANSI inch square tube
2 x 2 x 0.25 (50.8 mm square, 6.35 mm wall).

## D1. 3D sketch

`IModelDoc2.Insert3DSketch2(True)` opens a 3D sketch. With `AddToDB`
set, `ISketchManager.CreateLine(x1, y1, z1, x2, y2, z2)` (metres) puts
lines exactly where asked. `ISketchManager.InsertSketch(True)`, which
`exit_sketch` already calls, closes a 3D sketch too: `GetActiveSketch2`
is `None` afterwards. Segment names come from `ISketchSegment.GetName()`
(`Line1`...), and the sketch is `3DSketch1`.

`create_3d_sketch` sets the adapter's sketch state (`currentSketch`,
`currentSketchManager`, `AddToDB`) the same way `create_sketch` does, so
`exit_sketch` and the entity registry work unchanged. `add_3d_line`
returns both the registry id and the segment name. `add_line` is
unchanged: it stays 2D and puts z = 0 in a 3D sketch.

## D2. Profiles

The library folder is `GetUserPreferenceStringValue(29)`
(swFileLocationsWeldmentProfiles), for example
`C:\ProgramData\SOLIDWORKS\SOLIDWORKS 2025\Weldment Profiles`. Its
layout is `<standard>\<type>.sldlfp`, where each size is a configuration.
`ISldWorks.GetConfigurationNames(path)` reads the sizes without opening
the file (`square tube.sldlfp` gives `2 x 2 x 0.25`, `3 x 3 x 0.25`,
`4 x 4 x 0.25`). Older libraries use one file per size, with
`<standard>\<type>\<size>.sldlfp` and no configurations. Both layouts
are listed, and a profile is addressed as standard + type + size in
either.

Index 29 is not in the type library's enums. If it returns nothing, the
adapter falls back to `<ProgramData>\SOLIDWORKS\SOLIDWORKS <year>\weldment profiles`.

## D3. Structural member

Sequence (it worked on the first try):

1. If `IPartDoc.IsWeldment()` is false, call `InsertWeldmentFeature()`.
2. For each group, call `FeatureManager.CreateStructuralMemberGroup()`
   and set `Segments` to a `VARIANT(VT_ARRAY | VT_DISPATCH)` of
   `ISketchSegment`. Set `ApplyCornerTreatment` / `CornerTreatmentType`,
   `GapWithinGroup`, `GapForOtherGroups` (metres), `Angle`, and
   `MirrorProfile` / `MirrorProfileAxis` as needed.
3. Call `InsertStructuralWeldment5(path, 1, True, groups_array, size)`.
   The size is the configuration name. The return value is the
   `IFeature`, or `None` on failure.

The segments are looked up by name from the named sketch's
`GetSketchSegments()`. An unknown name is an invalid-input error that
lists the names the sketch does have.

Findings:
- One group per contiguous chain. A group whose segments branch (the
  rectangle plus the leg) returns `None` and builds nothing. The error says
  to split the segments into groups, each a chain without branches or a set
  of parallel segments.
- `CornerTreatmentType` 1 = end miter (members 550.8 / 350.8 mm, ANGLE1
  45°). Values 2 and 3 (end butt 1/2) are stored and read back but build
  the same geometry as no treatment, both at creation and through
  `ModifyDefinition`. Phase 1 therefore accepts only `none` and `miter`.
  Butt corners come from Trim/Extend in phase 2, which has its own butt end
  conditions. (Pitfall to add.)
- `GapWithinGroup` 5 mm with a miter shortens each member's outer length by
  5·√2 = 7.07 mm (543.73). `GapForOtherGroups` 10 mm shortens the leg
  trimmed against the frame by 10 mm (374.6 → 364.6).
- A group in a later group set is trimmed against an earlier one: the leg
  stops at the frame tube's top face (400 − 25.4 = 374.6).
- `AccessSelections` / `ModifyDefinition` reject Python `None` for the
  component argument (type mismatch, as in pitfall #11). They need
  `VARIANT(VT_DISPATCH, None)`.

The result reads back the body count, volume and, from the cut list,
each folder's `LENGTH` and quantity, so an agent can check its member
lengths without another call.

## D4. Mock

The mock keeps a weldment state on the active part:
- 3D sketches, each with named lines (start and end points).
- Members built from them. Each member's length is the line length;
  miter or gap adjustments are not modelled. The mock reports the input
  shape, not the geometry.
- Cut list folders grouped by profile and length.

`get_cut_list_properties` on the mock returns those folders for a weldment
part. The mock mirrors the spec's error cases:
- no part
- no 3D sketch open
- unknown segment
- unknown profile or size
- a group that branches (segments sharing an end point with more than two
  other segments in the group)

## D5. Units and corner names

- Inputs: mm and degrees. COM takes metres and radians.
- `corner_treatment`: `none` | `miter` in phase 1. `butt1` / `butt2` are
  added in phase 2 through Trim/Extend.
- `rotation_deg` maps to `IStructuralMemberGroup.Angle` in radians. The
  live test checks it: a 2 x 3 rectangular tube rotated 90° swaps its box
  extents.
