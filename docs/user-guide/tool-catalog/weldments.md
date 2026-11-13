# Weldment Tools

Build weldment frames: draw the path as a 3D sketch, pick a profile from the weldment profile library (or save your own into it), lay structural members along the lines with mitred corners and gaps, read and edit them, then trim them into butt or miter joints, cap open ends and add gussets. Manage the cut list folders and put the cut list table on a drawing. Read member lengths back with [`get_cut_list_properties`](engineering-data.md#get_cut_list_properties).

> **Prerequisite:** An active Part document. Inputs are in millimetres and degrees.

**Total tools in this category: 12**

A typical order: `create_3d_sketch` → `add_3d_line` (one per member) → `exit_sketch` → `list_weldment_profiles` → `add_structural_member` → `trim_extend_members` / `add_end_cap` / `add_gusset`.

To change a member later, use `get_structural_member` and `edit_structural_member`. To use a profile the library lacks, draw its cross-section and save it with `create_weldment_profile`. Rename, describe or exclude cut list folders with `manage_cut_list`, and table them on a drawing with `insert_weldment_cut_list`.

The last three tools name members and faces by a point in mm on a face (within 0.5 mm), as the sheet metal tools do; `list_faces` reports face points.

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

Each group:

| Field | Type | Default | Description |
|-------|------|---------|-------------|
| `segments` | `list[str]` | | Segment names, e.g. `["Line1", "Line2"]` |
| `corner_treatment` | `str` | `miter` | `miter` or `none` |
| `gap_within_group_mm` | `float` | | Gap at this group's corners |
| `gap_other_groups_mm` | `float` | | Gap where this group is trimmed against earlier groups |
| `rotation_deg` | `float` | `0` | Rotate the profile about the path |

A group is a chain of connected segments without branches, or a set of parallel segments. Segments meeting at a T or a cross go in different groups, and a later group is trimmed against the earlier ones. A group that branches is `invalid_input` and nothing is built. Butt joints are not offered: SOLIDWORKS ignores them on the member feature (see COM pitfall #41).

**Returns:** `feature`, `weldment_added`, `profile_path`, `size`, `groups`, `body_count`, `volume_mm3`, and `members`, one per cut list folder, with `folder`, `quantity`, `length_mm` and `description`.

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

Trim members against other members or a face (SOLIDWORKS Trim/Extend). Build the members with `corner_treatment: none` where you want butt joints, then join each corner here.

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `corner_type` | `str` | ✅ | | `end_butt1`, `end_butt2`, `end_miter` or `end_trim` |
| `trim_points_mm` | `list` | ✅ | | A point on each member to trim |
| `boundary_points_mm` | `list` | ✅ | | A point on each boundary member, or on the boundary face |
| `boundary` | `str` | | `bodies` | `bodies` or `face` (`face` for `end_trim` only) |
| `gap_mm` | `float` | | `0` | Weld gap at a butt or miter corner |

- `end_butt1`: the member to trim stops at the boundary member's face, and the boundary member runs through the corner. `end_butt2` is the reverse. Each corner type takes one member on each side.
- `end_trim` cuts the members where they cross the boundary and keeps both pieces (the offcut becomes its own body). It does not extend a member that falls short, and it takes no gap.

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

### `get_structural_member`

Read a structural member feature: its profile and groups. Read-only.

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `feature_name` | `str` | ✅ | | The member feature, as `add_structural_member` named it |

**Returns:** `feature`, `profile_path`, `standard`, `profile_type`, `size` and `groups`, each with `group`, `segments`, `corner_treatment`, `gap_within_group_mm`, `gap_other_groups_mm` and `rotation_deg`.

---

### `edit_structural_member`

Change an existing member: a new size, a new profile, or a group's corner treatment, gaps or rotation. The members rebuild in place. Fields left out stay as they are.

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `feature_name` | `str` | ✅ | | The member feature |
| `size` | `str` | | | New size; alone, it keeps the profile type |
| `standard` / `profile_type` | `str` | together | | A new profile from the library |
| `groups` | `list` | | `[]` | Per `group` (from 1): `corner_treatment`, `gap_within_group_mm`, `gap_other_groups_mm`, `rotation_deg` |

SOLIDWORKS renames the feature after its new profile ("square tube 2 x 2 x 0.25(1)" becomes "Square tube 3 X 3 X 0.25(1)"), so use the returned `feature` from then on; `renamed_from` holds the old name. Segment membership can't be edited; build a new member for a new path. To change one corner only, use `trim_extend_members`: corner management in SOLIDWORKS covers Structural System members, not these.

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
- **Folder changes** (`rename_to`, `properties`, `exclude`) need `folder`. An unknown folder or a name another folder has is refused, and the message lists the folders.
- **Exclude** keeps the bodies in the part. Only the table leaves them out.
- **Properties** become columns of a cut list table inserted without a template.

**Returns:**
- `automatic`, `automatic_update` and `updated`;
- `changes`, what was done;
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
