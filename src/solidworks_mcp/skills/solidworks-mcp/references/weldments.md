# Weldments

How to build, join, change and list a weldment frame. Points are in mm.

A weldment is a frame of structural members (tube, pipe, angle, beam) laid
along sketch lines. Draw the path first: `create_3d_sketch`, one
`add_3d_line` per member (points in **mm**; each call returns the line's
segment name, `Line1`...) or `add_3d_arc` for a curved one (start, a point on
the arc, end: `Arc1`...), then `exit_sketch`. `get_sketch_lengths` reads every
segment's length and the total. A flat frame can use a 2D
sketch instead. Find the profile with `list_weldment_profiles` (give a
standard to see its sizes), then `add_structural_member` with the sketch,
the profile (`standard`, `profile_type`, `size`) and `groups`. The first
member turns the part into a weldment.

Groups decide how members meet. A group is a chain of connected segments
without branches (a rectangle) or a set of parallel segments; members meeting
at a T or a cross go in different groups. Each group's corners are mitred,
butted (`butt1` / `butt2`: one member runs through, the other stops at its
face) or left overlapping (`none`), and a later group is trimmed against the
earlier ones (a leg stops at the frame tube's face). `align_with_segment` with
`align_axis` (`horizontal` / `vertical`) turns the profile so that axis follows
a segment, e.g. slanted legs whose vertical axis lines up with the base. `gap_within_group_mm`
opens the mitred corners, `gap_other_groups_mm` the trims. Check each
member's length in the result's members list (the cut list's LENGTH: a mitred
member's outer length) or with `get_cut_list_properties`.

To join one corner of two members, use `trim_extend_members` ("end_butt1":
the member to trim stops at the other's face; "end_butt2": the reverse;
"end_miter"; `gap_mm` for a weld gap). To cut members flat at a face ("trim
the legs cleanly to the rails"), use `trim_members_to_plane` with a point on
each member and a point on the flat face (or a point and a normal). Trim/Extend's
end trim does nothing through the API and is refused; for a member butting
another at a T (End Trim), give `trim_members_to_plane` `extend: true` so the
member first reaches past the face, and `gap_mm` for a weld gap. To mitre three
or more members meeting at one sketch point (a leg and two rails), use
`miter_corner` with their segment names and `gap_mm` for the gap between the
mitred faces. Ends already cut at an angle there (by a group's miter or a
plane trim) are squared off and rebuilt first. Close an open tube end with `add_end_cap` and stiffen a
corner with `add_gusset`. These tools name members and faces by a point in
**mm** on a flat face of the member, as the sheet metal tools do.

To change a member later (a bigger tube, another profile, a group's corner
treatment, gaps or rotation), read it with `get_structural_member` and change
it with `edit_structural_member`; trims, caps and gussets follow. The feature
is renamed after its new profile, so use the `feature` the edit returns.

`pierce_point` (on add or edit) sets where the path runs through the profile:
"center" (default), "top_mid", "bottom_mid", "left_mid", "right_mid", a corner
("top_left"...), or `[u, v]` in mm in the profile sketch. It is one point per
member feature, so members needing different pierce points go in separate
features. Do not draw offset path lines or copies of a profile to fake it.

When the drawing calls for a profile the library lacks, draw its cross-section
in a 2D sketch on a plane through the origin (the origin is where the path
runs), `exit_sketch`, and save it with `create_weldment_profile` under a
standard, type and size. That closes the profile document: `create_part` for
the weldment, then use the profile like any other. A weldment can mix several
member features, custom profiles and plates (extrude with `merge_result`
false so the plate stays its own body); each gets its own cut list folder.

The cut list groups identical bodies into folders. `manage_cut_list` with no
input updates it and lists the folders (name, quantity, length). Give
`folder` with `rename_to`, `properties` (e.g. FINISH) or `exclude` to change
one, and `automatic` / `automatic_update` for the settings. A weldment saved
with automatic cut list off has no folders (the result's `note` says so):
`manage_cut_list` with `automatic: true` makes them. For the drawing,
save the part, `create_drawing`, add a view of it, then
`insert_weldment_cut_list` with the view's name: one row per folder that is
not excluded (ITEM NO., QTY., DESCRIPTION, LENGTH). Check the rows against
the drawing's cut list.
