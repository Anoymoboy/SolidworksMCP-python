# Weldment Tools

Build weldment frames: draw the path as a 3D sketch of lines and arcs, pick a profile from the weldment profile library (or save your own into it), lay structural members along them with mitred or butted corners, gaps and an aligned profile, read and edit them, then trim them into butt or miter joints, cut them flat at a face, join three or more in one miter, cap open ends and add gussets. Check a sketch's length and one member's mass. Manage the cut list folders and put the cut list table on a drawing. Read member lengths back with [`get_cut_list_properties`](engineering-data.md#get_cut_list_properties).

> **Prerequisite:** An active Part document. Inputs are in millimetres and degrees.

**Total tools in this category: 17**

A typical order: `create_3d_sketch` → `add_3d_line` / `add_3d_arc` (one per member) → `exit_sketch` → `get_sketch_lengths` → `list_weldment_profiles` → `add_structural_member` → `trim_members_to_plane` / `miter_corner` / `trim_extend_members` / `add_end_cap` / `add_gusset` → `get_body_mass_properties`.

To change a member later, use `get_structural_member` and `edit_structural_member`. To use a profile the library lacks, draw its cross-section and save it with `create_weldment_profile`. Rename, describe or exclude cut list folders with `manage_cut_list`, and table them on a drawing with `insert_weldment_cut_list`.

The trimming, capping, gusset and body mass tools name members and faces by a point in mm on a face (within 0.5 mm), as the sheet metal tools do; `list_faces` reports face points.

---

### `create_3d_sketch`

Open a 3D sketch on the active part. Lines go in with `add_3d_line`; `exit_sketch` closes it. No parameters.

**Returns:** `data` is the sketch name, e.g. `3DSketch1`.

---

### `add_3d_line`

Add a straight line between two points in space to the open 3D sketch. Lines that share an end point join there.

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `start_mm` | `[x, y, z]` | ✅ | | Start point, mm |
| `end_mm` | `[x, y, z]` | ✅ | | End point, mm |

**Returns:** `segment_name` (e.g. `Line1`, what `add_structural_member` takes), `entity_id`, `sketch`, `length_mm`.

---

### `add_3d_arc`

Add a circular arc through three points to the open 3D sketch: it runs from `start_mm` through `through_mm` to `end_mm`, in the plane they span. A semicircle needs `through_mm` at its midpoint, because its ends and centre lie on one line.

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `start_mm` | `[x, y, z]` | ✅ | | Start point, mm |
| `through_mm` | `[x, y, z]` | ✅ | | A point on the arc between the ends |
| `end_mm` | `[x, y, z]` | ✅ | | End point, mm |

Coincident or collinear points are `invalid_input`.

**Returns:** `segment_name` (e.g. `Arc1`), `entity_id`, `sketch`, `length_mm`, `radius_mm`, `center_mm`.

The arc SOLIDWORKS made is read back: if its length or radius differs from the circle through the three points (more than 0.01 mm or 0.1 %), it is undone and the error says what was made. Measured live: 3 mm elbow arcs among 100-400 mm lines, with the view zoomed out, come out exactly as asked.

**Example:** the R500 end of a 1700 × 1000 base: `start_mm [1700, 0, 0]`, `through_mm [2200, 0, -500]`, `end_mm [1700, 0, -1000]` gives `Arc1`, 1570.80 mm, centred at (1700, 0, -500).

---

### `get_sketch_lengths`

Read every segment's length in a 2D or 3D sketch, and the totals (what Tools > Measure shows for all its entities). Read-only.

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `sketch_name` | `str` | ✅ | | e.g. `3DSketch1` |

**Returns:** `sketch`, `segments` (`name`, `type`, `length_mm`, `construction`), `segment_count`, `total_length_mm`, `total_without_construction_mm`.

**Example:** the weldment sample benchmark's Q2 frame: a 1700 × 1000 base with an R500 end, the same outline 123.43 mm in at 700 mm up, and four slanted legs. Its 12 segments total 13924.58 mm.

---

### `list_weldment_profiles`

List the profiles installed on this machine, from the folder set in SOLIDWORKS under *Tools > Options > File Locations > Weldment Profiles*. Both library layouts are read: one file per profile type with each size a configuration, and one file per size.

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `standard` | `str` | | | Keep only this standard, e.g. `ansi inch`; sizes are listed only when it is given |
| `profile_type` | `str` | | | Keep only this type, e.g. `square tube` |

**Returns:** `library` and `standards`, each with `name` and `types` (`name`, `path`, `layout`, `sizes`). An unknown standard or type is `invalid_input` naming the ones that exist.

---

### `add_structural_member`

Build structural members along segments of a closed 2D or 3D sketch. The first call adds the Weldment feature.

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `sketch_name` | `str` | ✅ | | The path sketch, e.g. `3DSketch1` |
| `standard` | `str` | ✅ | | Profile standard, e.g. `ansi inch` |
| `profile_type` | `str` | ✅ | | Profile type, e.g. `square tube` |
| `size` | `str` | ✅ unless the profile has one size | | e.g. `2 x 2 x 0.25` |
| `groups` | `list` | ✅ | | Groups of segments, built in order |
| `pierce_point` | `str` or `[u, v]` | | `center` | Where the path runs through the profile, for every group of this member |

Each group:

| Field | Type | Default | Description |
|-------|------|---------|-------------|
| `segments` | `list[str]` | | Segment names, e.g. `["Line1", "Line2"]` |
| `corner_treatment` | `str` | `miter` | `miter`, `butt1`, `butt2` or `none` |
| `gap_within_group_mm` | `float` | | Gap at this group's corners |
| `gap_other_groups_mm` | `float` | | Gap where this group is trimmed against earlier groups |
| `rotation_deg` | `float` | `0` | Rotate the profile about the path |
| `align_with_segment` | `str` | | A segment of the path sketch one profile axis lines up with |
| `align_axis` | `str` | `horizontal` | Which profile axis follows it: `horizontal` or `vertical` |

A group is a chain of connected segments without branches, or a set of parallel segments. Segments meeting at a T or a cross go in different groups, and a later group is trimmed against the earlier ones (along their faces, so a slanted member may be cut on a curve: use `trim_members_to_plane` for a flat cut). A group that branches is `invalid_input` and nothing is built.

- **Butt corners:** `butt1` and `butt2` run one member through each corner and stop the other at its face. The two pick opposite members.
- **Alignment:** `align_with_segment` and `align_axis` turn the profile so its horizontal or vertical axis follows a segment. Use them when an benchmark says "the vertical axis of the profile is aligned with segment #1" for slanted legs.
- **Pierce point:** `pierce_point` is where the path segment runs through the profile. `center` (the default) is the profile sketch's origin. A named point is taken from the box around the profile's outline: `top_mid`, `bottom_mid`, `left_mid`, `right_mid`, or a corner (`top_left`, `top_right`, `bottom_left`, `bottom_right`). `[u, v]` is any point in mm in the profile sketch, inside that box. SOLIDWORKS keeps one pierce point per member feature, so it applies to every group; for different pierce points, build separate members. A point that is not already a vertex of the profile is added to the member's own profile sketch (the library file is not changed).

**Returns:** `feature`, `weldment_added`, `profile_path`, `size`, `pierce_point_mm` (`null` for the centre), `groups`, `body_count`, `volume_mm3`, and `members`, one per cut list folder, with `folder`, `quantity`, `length_mm` and `description`.

**Example (pierce point):** weldment benchmark Q17. Two vertical legs in a 46 × 72 mm tube, "the pierce point of one of the shorter sides" on the sketch line and the 72 mm side along the lower rails: `pierce_point: "bottom_mid"`, each group `align_with_segment` its rail segment with `align_axis: "vertical"`, and `rotation_deg: 180` so the legs sit on the side the drawing shows. Each leg's centre of mass is 36 mm from its sketch line.

**Example:** a 500 × 300 mm rectangle (`Line1`–`Line4`) with a 400 mm leg up from a corner (`Line5`), in ANSI inch square tube 2 x 2 x 0.25:

```json
{
  "sketch_name": "3DSketch1",
  "standard": "ansi inch",
  "profile_type": "square tube",
  "size": "2 x 2 x 0.25",
  "groups": [
    {"segments": ["Line1", "Line2", "Line3", "Line4"]},
    {"segments": ["Line5"]}
  ]
}
```

This gives 5 bodies: two 550.8 mm and two 350.8 mm mitred members (the cut list gives the outer length), and a 374.6 mm leg trimmed to the frame's top face. With `gap_within_group_mm: 5` the mitred members lose 5·√2 mm each (543.73, 343.73), and with `gap_other_groups_mm: 10` on the leg it loses 10 mm (364.6).

---

### `trim_extend_members`

Join two members whose ends meet at one corner (SOLIDWORKS Trim/Extend), e.g. to put a weld gap on one corner.

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `corner_type` | `str` | ✅ | | `end_butt1`, `end_butt2` or `end_miter` |
| `trim_points_mm` | `list` | ✅ | | A point on the member to trim |
| `boundary_points_mm` | `list` | ✅ | | A point on the boundary member |
| `boundary` | `str` | | `bodies` | `bodies` |
| `gap_mm` | `float` | | `0` | Weld gap at the corner |

- `end_butt1`: the member to trim stops at the boundary member's face, and the boundary member runs through the corner. `end_butt2` is the reverse.
- `end_trim` and `boundary: face` are refused (`invalid_input`). Trim/Extend's end trim changes no member through the API (COM pitfall #45). Cut members at a face with `trim_members_to_plane`; for a member butting another at a T, give it `extend: true` (and `gap_mm` for a weld gap).
- For butt corners along a whole group, use `corner_treatment` `butt1` / `butt2` in `add_structural_member`. For three or more members in one miter, use `miter_corner`.

**Returns:** `feature`, `corner_type`, `volume_before_mm3`, `volume_mm3`, `body_count` and `members` (cut list lengths).

**Example:** an L of two members (400 mm along x, 300 mm along y) built with no corner treatment, then `end_butt1` with the x member to trim: the y member is 325.4 mm (it runs through the corner) and the x member 374.6 mm. With `gap_mm: 2` the x member is 372.6 mm.

---

### `add_end_cap`

Close the open end of a tube or pipe member with a plate.

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `face_point_mm` | `[x, y, z]` | ✅ | | A point on the member's open end face |
| `thickness_mm` | `float` | ✅ | | Cap thickness |
| `direction` | `str` | | `outward` | `outward` (beyond the end) or `inward` |
| `offset_mm` | `float` | | | Inset from the member's outer edges |
| `thickness_ratio` | `float` | | `0.5` | Inset as a fraction of the wall, when `offset_mm` is left out |
| `chamfer_mm` | `float` | | | Chamfer on the cap's corners |

**Returns:** `feature`, `direction`, `volume_before_mm3`, `volume_mm3`, `body_count`.

**Example:** a 5 mm cap inset 3 mm on 2 x 2 x 0.25 square tube (50.8 mm) is a 44.8 mm square plate: 10035.2 mm³.

---

### `add_gusset`

Stiffen the corner where two members meet with a gusset plate.

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `face_points_mm` | `list` | ✅ | | Two points, one on each flat face it joins (e.g. the inner side faces of an L) |
| `leg1_mm` / `leg2_mm` | `float` | ✅ | | Legs along the first and second face |
| `thickness_mm` | `float` | ✅ | | Plate thickness |
| `profile` | `str` | | `triangular` | `triangular` or `polygonal` |
| `polygon_edge_mm` | `float` | polygonal | | Straight length kept along each face before the corner is cut off |
| `thickness_side` | `str` | | `both` | `both` (centred), `side1` or `side2` |
| `location` | `str` | | `mid` | `mid`, `start` or `end` of the faces' shared edge |

**Returns:** `feature`, `profile`, `volume_before_mm3`, `volume_mm3`, `body_count`.

**Example:** in a mitred L corner, a 50 × 50 mm triangular gusset 5 mm thick adds 6250 mm³; a polygonal one with a 20 mm edge adds (2500 − 30²/2) × 5 = 10250 mm³.

---

### `trim_members_to_plane`

Cut members flat at a plane, e.g. legs "trimmed cleanly" to the faces of the rails they meet. Only the members given are cut.

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `member_points_mm` | `list` | ✅ | | A point on a face of each member to cut |
| `face_point_mm` | `[x, y, z]` | one of | | A point on a flat face of another member: the cut follows its plane and keeps the side the face looks toward |
| `point_mm`, `normal` | `[x, y, z]` | the two | | A point on the plane and its normal, pointing to the side to keep |
| `extend` | `bool` | | `false` | First lengthen each member past the plane, so it ends flush |
| `gap_mm` | `float` | | `0` | Cut this far from the plane, on the kept side (a weld gap) |

The plane must cross every member, or the call is `invalid_input`. It adds a hidden plane (from a hidden helper 3D sketch) and one Cut With Surface feature scoped to the members.

- **Extend (End Trim at a T):** a member meeting another at an angle, or stopping short of it, would otherwise keep uncut corners or never reach the face. With `extend: true` the member's end facing the plane is pushed along its axis (Move Face) until all of it is past the cut. An end already cut at an angle is first squared off just inside its deepest point. A member parallel to the plane is `invalid_input`.
- **Gap:** `gap_mm` moves the cut plane that far toward the kept side, so the member ends `gap_mm` short of the face.

**Returns:** `feature`, `plane`, `plane_point_mm` (the cut, after the gap), `kept_side_normal`, `gap_mm`, `extended` (the features that lengthened members), `members_cut`, `volume_before_mm3`, `volume_mm3`, `body_count`, `members`.

**Example:** the sample benchmark's Q4. Four slanted legs are cut at the bottom rails' top face (`face_point_mm [0, 45, -500]`) and at the top rails' bottom face (`[123.43, 655, -500]`). The part then weighs 94379.41 g in 1060 Alloy.

**Example (extend and gap):** weldment benchmark Q11. A 72 × 46 mm diagonal at 45° in the top of a frame butts two rails with a 4 mm gap. Cut it twice with `extend: true` and `gap_mm: 4`, at each rail's inner face. It comes out at 440,012.75 mm³, which is 672 mm² × 463√2 mm, with no notches.

---

### `miter_corner`

Join two or more members that meet at a sketch point in one mitred corner. Each member is cut by the plane bisecting it with every other member there. This is what SOLIDWORKS makes when every group at the corner has trim order 1. The API cannot set trim order on classic members, and corner treatment alone mitres only two of three.

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `sketch_name` | `str` | ✅ | | The path sketch the members were built on |
| `segments` | `list[str]` | ✅ | | Two or more straight segments sharing one end point |
| `gap_mm` | `float` | | `0` | Gap between each pair of mitred faces |

- **Angled ends:** a member whose end at the corner was already cut at an angle (by its group's miter or butt treatment, or a plane trim) is squared off just inside that cut first. Move Face then rebuilds the material, so the result is as if the end had been square. `squared_off` names those members.
- **Extension:** members are then extended past the corner (Move Face), so ones that stopped short meet in the miter.
- **Gap:** each member is set back `gap_mm / 2` from every bisecting plane, so each pair of faces is `gap_mm` apart, as SOLIDWORKS' gap within group does. A 3 mm gap on a 45° miter shortens a member's centre line by 1.5 / sin 45° = 2.121 mm.

**Returns:** `corner_mm`, `corner_members` (`segment`, `volume_before_mm3`, `volume_mm3`), `gap_mm`, `squared_off`, `features`, `volume_before_mm3`, `volume_mm3`, `body_count`, `members`.

**Example:** the sample benchmark's Q5: the front-left leg and the two top rails at its top corner. The leg, already cut at the bottom rails' face, weighs 4602.03 g (the benchmark's answer is 4602.12).

**Example (gap, mitred rails):** weldment benchmark Q9. In a frame of 37 × 37 × 3 mm tube whose top rails are already mitred with a 3 mm gap, mitre the leg and the two rails at their corner with `gap_mm: 3`. Both rails are squared off first, and the leg comes out at 240,457.50 mm³: 649.24 g in 1060 Alloy.

---

### `get_body_mass_properties`

Measure the mass, volume and centre of mass of chosen bodies, or list every solid body's (what Tools > Mass Properties shows with bodies selected). Read-only.

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `body_points_mm` | `list` | | every body | A point on a face of each body |

**Returns:** `bodies`, each with `name`, `mass_kg`, `mass_g`, `volume_mm3` and `center_of_mass_mm`, and `total`, the same for all of them together. Mass follows the material (`set_material`). For the whole part use `get_mass_properties`.

---

### `get_structural_member`

Read a structural member feature: its profile and groups. Read-only.

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `feature_name` | `str` | ✅ | | The member feature, as `add_structural_member` named it |

**Returns:** `feature`, `profile_path`, `standard`, `profile_type`, `size`, `pierce_point_mm` (the pierce point in mm in the profile sketch; `[0, 0]` is its origin) and `groups`, each with `group`, `segments`, `corner_treatment`, `gap_within_group_mm`, `gap_other_groups_mm`, `rotation_deg`, `align_with_segment` and `align_axis`.

---

### `edit_structural_member`

Change an existing member: a new size, a new profile, or a group's corner treatment, gaps or rotation. The members rebuild in place. Fields left out stay as they are.

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `feature_name` | `str` | ✅ | | The member feature |
| `size` | `str` | | | New size; alone, it keeps the profile type |
| `standard` / `profile_type` | `str` | together | | A new profile from the library |
| `groups` | `list` | | `[]` | Per `group` (from 1): `corner_treatment`, `gap_within_group_mm`, `gap_other_groups_mm`, `rotation_deg`, `align_with_segment`, `align_axis` |
| `pierce_point` | `str` or `[u, v]` | | | A new pierce point, as in `add_structural_member` |

The groups are edited in place and committed with the feature's definition. Some parts refuse a rewrite of the whole group list ("Groups can not be set", seen on the weldment benchmark's D3 part), and the edit no longer depends on it.

SOLIDWORKS renames the feature after its new profile ("square tube 2 x 2 x 0.25(1)" becomes "Square tube 3 X 3 X 0.25(1)"), so use the returned `feature` from then on; `renamed_from` holds the old name. Segment membership can't be edited; build a new member for a new path. To change one corner only, use `trim_extend_members` (two members) or `miter_corner` (two or more): corner management in SOLIDWORKS covers Structural System members, not these.

**Returns:** as `get_structural_member`, plus `renamed_from`, `body_count`, `volume_mm3` and `members` (cut list lengths).

**Example:** the mitred 500 × 300 mm frame with a 400 mm leg in 2 x 2 x 0.25 tube, edited to `size: "3 x 3 x 0.25"`: the members become 576.2 and 376.2 mm and the leg 361.9 mm.

---

### `create_weldment_profile`

Save a 2D sketch as a custom profile in the SOLIDWORKS weldment profile library, so `add_structural_member` (and `list_weldment_profiles`) find it.

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `sketch_name` | `str` | ✅ | | The closed profile sketch, e.g. `Sketch1` |
| `standard` | `str` | ✅ | | Library standard folder (created if new) |
| `profile_type` | `str` | ✅ | | Profile type folder (created if new) |
| `size` | `str` | ✅ | | The size: the file name, and the `size` for `add_structural_member` |
| `description` | `str` | | `<PROFILE TYPE> <SIZE>` | Cut list DESCRIPTION |
| `overwrite` | `bool` | | `false` | Replace a size that is already saved |

- **The sketch:** draw the cross-section on a plane through the origin. The origin becomes the point the member's path runs through. A tube is two closed loops, one inside the other.
- **Where it goes:** the file is `<library>/<standard>/<profile_type>/<size>.sldlfp`, one file per size. Add more sizes with more calls.
- **Refused names:** `\ / : * ? " < > |` and leading or trailing spaces, because the names become folders and files.
- **Clashes:** an existing size is refused unless `overwrite` is set. So is a type that the standard already holds as a configured file.
- **Afterwards:** the profile document is closed, so start the weldment with `create_part`.

**Returns:** `path`, `standard`, `profile_type`, `size`, `description`, `profile_document_closed`.

**Example:** a 40 × 20 mm rectangle with a 34 × 14 mm rectangle inside, saved as `my profiles` / `flat tube` / `40 x 20 x 3`. A 300 mm member built with it is (40·20 − 34·14) × 300 = 97200 mm³, and its cut list folder is "FLAT TUBE 40 X 20 X 3".

---

### Advanced weldment parts

One weldment part can mix:
- **Several member features**, each with its own profile: call `add_structural_member` again on other segments of the same sketch, or on another sketch.
- **Custom profiles**, from `create_weldment_profile`.
- **Plates and other bodies**, from the modeling tools: a plate sketched on a plane and extruded with `merge_result: false` stays its own body.

Each kind gets its own cut list folder.

For example: a mitred frame in square tube, four legs in a custom flat tube, and a 6 mm top plate make 9 bodies. The legs' folder holds all four (374.6 mm each).

---

### `manage_cut_list`

Update the active part's cut list and list its folders, or change one folder or the cut list settings. With no input it only updates and lists.

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `folder` | `str` | | | The folder to change, by name (any case) |
| `rename_to` | `str` | | | A new name for it, unique among the folders |
| `properties` | `dict[str, str]` | | | Text properties to set on it, e.g. `{"FINISH": "PAINT BLACK"}` |
| `exclude` | `bool` | | | `true` leaves the folder out of the drawing's cut list table; `false` puts it back |
| `automatic` | `bool` | | | Automatic cut list on or off |
| `automatic_update` | `bool` | | | Automatic update on or off |

- **Order:** the automatic settings, then the folder changes, then a cut list update.
- **No folders yet:** a weldment saved with automatic cut list off has no folders. `automatic: true` sorts its bodies into folders; without it, `folders` is empty and `note` says so. Turning automatic off again keeps the folders already made.
- **Folder changes** (`rename_to`, `properties`, `exclude`) need `folder`. An unknown folder or a name another folder has is refused, and the message lists the folders.
- **Exclude** keeps the bodies in the part. Only the table leaves them out.
- **Properties** become columns of a cut list table inserted without a template.

**Returns:**
- `automatic`, `automatic_update` and `updated`;
- `changes`, what was done;
- `note`, set when the part has no folders yet;
- `folder`, the changed folder with all its `properties`;
- `folders`, each with `name`, `body_count`, `excluded`, `quantity`, `length_mm` and `description`.

**Example:** the mitred 500 × 300 frame with a 400 mm leg has three folders: 2 × 550.8, 2 × 350.8 and 1 × 374.6 mm. After renaming the first "Long rails" and excluding the leg's folder, a cut list table on the drawing has two rows.

---

### `insert_weldment_cut_list`

Insert the weldment cut list table for a view on the active drawing: one row per folder that is not excluded.

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `view_name` | `str` | ✅ | | A view of the saved weldment part, e.g. `Drawing View1` |
| `template_path` | `str` | | the install's `cut list.sldwldtbt` | A `.sldwldtbt` table template. With none found, every cut list property is a column |
| `x_mm`, `y_mm` | `float` | | the sheet format's anchor | Table position on the sheet; give both |

- **Placement:** the table is checked to lie on the sheet. A table placed by the anchor is slid back onto the sheet. One placed at `x_mm`, `y_mm` that runs off is an error naming the table box and the sheet size.
- **Columns** with the default template: ITEM NO., QTY., DESCRIPTION, LENGTH.

**Returns:** `view`, `template`, `row_count`, `columns`, `rows` (cell text), `table_box_mm`, `moved_onto_sheet`.
