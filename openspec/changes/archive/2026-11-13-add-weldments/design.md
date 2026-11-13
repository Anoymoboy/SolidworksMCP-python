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

## D6. Phase 2: Trim/Extend, end cap, gusset

Spike evidence: `spikes/weldments/probe_trim_cap_gusset.py` (SOLIDWORKS 2025,
2026-11-13). The test part is an L made of Line1 (0,0,0)-(400,0,0) and Line2
(0,0,0)-(0,300,0) in square tube 2 x 2 x 0.25, built without corner
treatment, so the two members overlap at the origin.

**Trim/Extend.** `IFeatureManager.InsertWeldmentTrimFeature2(end_cond,
options, gap, bodies_to_trim, boundary)` takes the bodies to trim and the
boundary (bodies or faces), each as a `VARIANT(VT_ARRAY | VT_DISPATCH)`.
Nothing needs to be selected. The `end_cond` values, with the x member to
trim and the y member as the boundary:

| end_cond | Result | Name |
|---|---|---|
| 1 | both members run to the outer corner (-25.4) | end miter |
| 2 | x member stops at the y member's face (x = 25.4); y runs through to -25.4 | end butt 1 |
| 3 | y member stops at the x member's face (y = 25.4); x runs through to -25.4 | end butt 2 |
| 0 | a member that overshoots the boundary loses the overlap and becomes two bodies (x -100..-25.4 and 25.4..400); a member that falls short is not extended | end trim |

Butt corners come from here (the member feature ignores them, D3).

`options` bit 8 applies the gap (`probe_trim_gap.py`). With a 2 mm gap:
- butt 1 / butt 2: the trimmed member stops at 27.4 instead of 25.4.
- miter: each end pulls back by 2/sqrt(2), ending at -23.99.
- end trim: the gap is ignored with every option value tried, so the tool
  refuses a gap there.

Bit 4 trimmed the butt member to 12.7, probably a coped cut. It is not
offered. No option value from 1 to 64 extended a short member, so the tool
trims only. An end trim keeps
both pieces; the result lists every body so an agent can see the offcut.

**End cap.** Select the member's end face (`IEntity.Select4`, mark 0). Then
call `InsertEndCapFeature3(thickness, use_offset, chamfer, offset,
thickness_ratio, chamfer_distance, corner_treatment, depth_offset, reverse,
inward)`. It returns the `End cap1` feature and a new body.
- Outward (`inward` 0): the cap sits at x 300..305.
- Inward (`inward` 1): the cap sits at x 295..300.
- With `use_offset` and a 3 mm offset, the cap is inset 3 mm from the
  outer edges: (50.8 − 6)² × 5 = 10035.2 mm³.
- Without `use_offset`, the inset is `thickness_ratio` × the wall thickness:
  (50.8 − 6.35)² × 5 = 9879.0 mm³ at ratio 0.5.
- A 2 mm corner chamfer (`chamfer` and `corner_treatment` both true)
  removes 4 × 2²/2 × 5 = 40 mm³.

The `IEndCapFeatureData` values read back match the inputs.

**Gusset.** `InsertGussetFeature3` reading the selection built nothing in
every combination tried. `InsertGussetFeature2(..., faces)`, with the two
supporting faces as an array, built on the first call. A 50 × 50 mm
triangle 5 mm thick added 6250.0 mm³ (½ × 50 × 50 × 5).
- `LocType`: 0 = the start of the faces' shared edge, 1 = its midpoint,
  2 = its end. On the tube, the shared flat edge runs z -12.7..12.7.
- `DirType`: 0 = thickness to one side, 1 = centred, 2 = to the other side.
- A polygonal profile (`BIsProfile` true) with `ProfileD3` = 20 mm added
  10250 mm³: 50·50 − 30²/2 = 2050 mm² × 5 mm.

**Picking.** Bodies and faces are named by a point in mm on a face, as the
sheet metal tools do. The face is the nearest one within 0.5 mm; a body is
that face's `GetBody()`.

## D7. Phase 3: editing a member, corner modification

Spike evidence: `spikes/weldments/probe_edit_member.py` (SOLIDWORKS 2025,
2026-11-13), on the 500 x 300 mm frame, mitred, in square tube 2 x 2 x 0.25.

**Editing.** Call `IFeature.GetDefinition` →
`IStructuralMemberFeatureData`, then `AccessSelections(model,
VARIANT(VT_DISPATCH, None))`, change the data, and call
`ModifyDefinition(data, model, null)`. Every edit returned True and rebuilt:

| Edit | Result |
|---|---|
| `ConfigurationName` "3 x 3 x 0.25" | members 576.2 / 376.2 (500 + 76.2), "TUBE, SQUARE 76.20 X 76.20" |
| `WeldmentProfilePath` rectangular tube + "3 x 2 x 0.25" | "TUBE, RECTANGULAR 76.20 X 50.80" |
| every group `ApplyCornerTreatment` False, `Angle` 30° | 500 / 300, members rotated |
| every group `GapWithinGroup` 5 mm | 543.73 / 343.73, the same as building with that gap |

Groups are read from `data.Groups`, changed one by one, and written back as
a `VT_ARRAY | VT_DISPATCH`.

**A stray profile sketch.** A size or profile change gives the member a new
profile sketch of its own (Sketch1 → Sketch12, under the member). It also
leaves an unused copy (Sketch11) at the top of the tree, drawn in the
graphics. A group-only edit leaves none. Deleting the copy keeps every body
and rebuilds cleanly (`probe_profile_sketch.py`). The edit therefore notes
the top-level sketches first, deletes any new one afterwards, and reports
them as `removed_stray_sketches`.

**Per-corner changes.** `IFeatureManager.GetCornerManagementFolders`
returns nothing for structural members built with
`InsertStructuralWeldment5`. The corner management interfaces
(`ICornerTreatmentGroupFolder`, `ICornerTreatmentFeatureData`) belong to
SOLIDWORKS' Structural System feature, which this change does not cover. On
classic members, an individual corner is changed with Trim/Extend
(`trim_extend_members`, D6): butt 1 / butt 2 / miter with a gap. Corner
modification is covered by:
- `edit_structural_member`, for a group's corner treatment and gaps;
- `trim_extend_members`, for one corner.

**Tools.**
- `get_structural_member` reads a member feature: profile path, standard,
  type, size, and each group's segment names, corner treatment, gaps and
  rotation.
- `edit_structural_member` changes the size (kept within the current
  profile file), or the profile (standard + type + size from the library),
  and per group (by 1-based number) the corner treatment, gaps and
  rotation. Segment membership is not editable; build a new member for a
  new path.

## D8. Phase 4: custom profiles, advanced weldment parts

Spike evidence: `spikes/weldments/probe_custom_profile.py` (SOLIDWORKS 2025,
2026-11-13).

**Saving a profile.** The profile is a part with a closed 2D sketch, drawn
on a plane through the origin, which becomes the member's pierce point.
Saving it to `<library>\<standard>\<type>\<size>.sldlfp` with
`IModelDoc2.SaveAs3(path, 0, 2)` returns 0 and writes the file. The library
folder accepts new files and folders from ordinary users (`BUILTIN\Users`:
add file, add subdirectory). Selecting the sketch first made no difference.

Using it: `list_weldment_profiles` lists it at once (layout
`file_per_size`), and a 300 mm member of a 40 × 20 mm tube with a 3 mm wall
measures (40·20 − 34·14) × 300 = 97200 mm³.

**Description.** A DESCRIPTION custom property on the profile part names the
cut list folder ("FLAT TUBE 40 X 20 X 3"). Without one the folder is
"Cut-List-Item1". The tool always sets one, defaulting to "<TYPE> <SIZE>"
in capitals.

**Layout.** New profiles use one file per size, so more sizes are more
calls with the same standard and type. A configured file `<type>.sldlfp`
of the same name already in the standard would clash; the tool refuses
that. It also refuses an existing size unless `overwrite` is set.

**After saving.** The open document is the profile file now; the tool closes
it, so the next `create_part` starts the weldment.

**Advanced part.** No new COM is needed. The live test combines:
- two member features with different profiles: the frame in square tube,
  and the legs in the custom profile;
- a plate body, extruded with `merge_result: false` from a plane on the
  frame's top face.

It checks the body count and that each of these has its own cut list folder.

## D9. Phase 5: cut list folders, the drawing cut list table

Spike evidence: `spikes/weldments/probe_cut_list.py` and
`smoke_phase5.py` (SOLIDWORKS 2025, 2026-11-13).

**The part.** The Solid Bodies folder's `IBodyFolder` sets automatic cut
list (`SetAutomaticCutList`) and automatic update (`SetAutomaticUpdate`);
both read back. `UpdateCutList` re-sorts. Each cut list folder is an
`IFeature` of type `CutListFolder`:
- `Name` renames it, and the name survives rebuilds and updates;
- `CustomPropertyManager.Add3(name, 30, value, 2)` sets a text property,
  replacing an existing value;
- `ExcludeFromCutList` leaves the folder out of the drawing's table while
  its bodies stay in the part.

`manage_cut_list` applies the automatic settings, then one folder's
changes, then an update, and reports every folder (name, body count,
excluded, quantity, length, description). A rename to a name another folder
has is refused before SOLIDWORKS sees it. Exclusion is per folder; the
proposal's "exclude a body" is a folder of one body.

**The drawing.** `IView.InsertWeldmentTable(use_anchor, x, y, anchor,
configuration, template)` returns `None` for a named configuration, even the
view's own; `""` works. The install's `cut list.sldwldtbt` (in the
`lang\english` folder that preferences 22 and 33-35 hold) gives ITEM NO.,
QTY., DESCRIPTION and LENGTH; no template gives every property as a column.
The frame with its leg excluded gives two rows, 2 × 550.8 and 2 × 350.8.
The table is placed and checked on the sheet as `insert_bom_table` does
(bottom-left anchor, slid back onto the sheet when anchored).
