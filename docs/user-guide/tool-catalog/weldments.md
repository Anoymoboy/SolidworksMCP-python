# Weldment Tools

Build weldment frames: draw the path as a 3D sketch, pick a profile from the weldment profile library, and lay structural members along the lines with mitred corners and gaps. Read member lengths back with [`get_cut_list_properties`](engineering-data.md#get_cut_list_properties).

> **Prerequisite:** An active Part document. Inputs are in millimetres and degrees.

**Total tools in this category: 4**

A typical order: `create_3d_sketch` → `add_3d_line` (one per member) → `exit_sketch` → `list_weldment_profiles` → `add_structural_member`.

Trim/Extend, end caps, gussets, member editing, custom profiles and cut list management come in later phases of the `add-weldments` change.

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
