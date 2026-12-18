# Modeling Tools

Create and manipulate SolidWorks parts, assemblies, and drawings. These are the foundational tools for any CAD workflow — opening files, creating features (extrude, revolve), and querying/setting driven dimensions.

> **Prerequisite:** An active SolidWorks session. Most feature tools require an open Part document.

**Total tools in this category: 54**

## Measured change

`create_extrusion`, `create_revolve` and `create_cut_extrude` report what the feature
actually did. Their success reply carries a `measured_change` block with
`volume_before_mm3`, `volume_after_mm3` and `volume_delta_mm3`; the bounding-box size
before and after; and the solid-body count before and after. If the feature reports
success but the volume did not change, the reply also has a `warning`: that is how
SolidWorks shows a feature it accepted without doing anything. Measuring never fails
the feature; any value that can't be read is `null` with a `note`. Finish a build with
`verify_model` (see [Analysis tools](analysis.md)).

**Which way a cut goes.** A one-way `create_cut_extrude` (`Blind` or `ThroughAll`)
goes along the sketch plane's normal. From a sketch on a face, or on a plane that
touches the body on one side only (a Top Plane sketch under a block extruded up from
it), that direction can point away from the material. The tool then cuts the other way
and its reply has `cut_extrude.direction_flipped: true`, so there's no need to guess
`reverse_direction`. For a sketch on a plane through the middle of a body, use
`ThroughAllBoth` (or `ThroughAll` with `both_directions: true`) to cut both sides. If
neither direction removes material, the error is `feature_not_built`: change the
sketch, its plane or the depth rather than retrying the same call.

---

### `open_model`

Open a part, assembly or drawing from disk and make it the active document.

**Prerequisite:** SolidWorks running

**Parameters:**

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `file_path` | `str` | ✅ | `` | Full path to the SolidWorks file (.sldprt, .sldasm, .slddrw) |

**Sample call:**

```json
{
  "file_path": "C:\\Temp\\mcp_demo\\part.sldprt"
}
```

---

### `create_part`

Create a new, empty part document and make it active, ready for `create_sketch`.

**Prerequisite:** SolidWorks running

**Parameters:**

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `name` | `str` | ✅ | `` | The document's title until it is saved (`SetTitle2`) |
| `template` | `str?` | — | `None` | Template file path for the new part |
| `units` | `str?` | — | `None` | Document units |
| `material` | `str?` | — | `None` | Material name |

**Sample call:**

```json
{
  "name": "MCP_Demo_Part"
}
```

---

### `create_assembly`

Create a new, empty assembly document and make it active, ready for `insert_component`.

**Prerequisite:** SolidWorks running

**Parameters:**

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `name` | `str` | ✅ | `` | Name for the new assembly |
| `template` | `str?` | — | `None` | Assembly template file path |
| `components` | `List[str]` | ✅ | `` | Component list |

**Sample call:**

```json
{
  "name": "MCP_Demo_Part",
  "components": []
}
```

---

### `insert_components`

Insert 1 to 100 saved parts or assemblies into the active assembly. Each
entry in `items` sets the component origin in assembly coordinates, in mm.
Give a configuration by name. Set `fixed` to true to fix the component or
false to float it. Omit either option to keep the SolidWorks default.

```json
{"items":[
  {"file_path":"C:/parts/bolt.SLDPRT","x_mm":10,"y_mm":0,"z_mm":5,"fixed":true},
  {"file_path":"C:/parts/bolt.SLDPRT","x_mm":50,"y_mm":0,"z_mm":5,"configuration":"Long"}
]}
```

After one rebuild, `inserted` lists each `name`, `file_path` and measured
`position_mm` ([x, y, z]) in request order. `count` gives the total.
The first insertion error stops the batch. Already inserted components stay
in the assembly, including an instance whose placement or fixing failed.
Check the error's `data` for the retained list, one-based `failed_item` and
`reason` before retrying. A null position means the transform was unreadable.

---

### `insert_component`

Insert a saved part or sub-assembly into the active assembly. SolidWorks puts
the centre of the part's bounding box at `x`, `y`, `z`; `anchor: origin`
puts the part's origin there instead, and `rotation` turns it. The reply's
`transform` reads the placement back. The first component is fixed.

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `file_path` | `str` | ✅ | | The `.sldprt` or `.sldasm` to insert |
| `x`, `y`, `z` | `float` | — | `0` | Position in mm from the assembly origin |
| `rotation` | `[rx, ry, rz]?` | — | `None` | Degrees about the assembly X, then Y, then Z axis |
| `anchor` | `center` / `origin` | — | `center` | The point the position places |
| `configuration` | `str?` | — | `None` | The file's configuration to show (case ignored) |

`configuration` is checked against the file's configurations, and the
reply's `configuration` reads back the one the component shows.

```json
{"file_path": "C:/parts/arm.SLDPRT", "x": 100, "rotation": [0, 0, 90], "anchor": "origin"}
```

---

### `set_component_configuration`

Switches which configuration of its file a component shows, e.g. a part's
`Long` variant. The name is checked against the file's configurations (an
unknown one is `not_found` and lists them). The reply reads the
configuration back, with `previous` and the file's `configurations`. The
component must be unsuppressed and resolved.

```json
{"component": "arm-1", "configuration": "Long"}
```

---

### `get_component_transform` / `set_component_transform`

`get_component_transform` reads where a component sits: `origin_mm`,
`center_mm` (bounding-box centre), `rotation_deg` and `axes` (where the
part's X, Y and Z axes point), and `fixed`. `set_component_transform` moves
and turns it: `position` is where the `anchor` goes (leave it out to turn in
place), `rotation` is measured from the unturned part (leave it out to keep
it). The fixed first component moves too. Mates win at the rebuild: a mated
component stays where they hold it, and the reply says `moved_as_asked:
false`.

```json
{"component": "arm-1", "position": [0, 100, 0], "rotation": [90, 0, 0]}
```

---

### `create_route`

Save the active assembly first. In Tools > Add-Ins, tick SOLIDWORKS Routing
and Start Up, then restart SolidWorks. The tool places the connector at the
origin and builds a harness from the end of its stub.

Give `connector_path` for an existing .sldprt or .sldasm connector. Leave
`configuration` empty for the default. Give at least one [x, y, z] point
in `points_mm`. For example, [[100, 0, 0], [100, 50, 0]] runs 100 mm
along X and then 50 mm along Y. Each point is measured from the same stub
end. Set `relative_to_stub` to false for absolute assembly coordinates.

To finish at a second connector, place it in the top assembly first.
Set `end_component` to its exact instance name from `insert_component` or
`list_components`, such as "db9 male-1". The tool adds a leg from the last
waypoint to that connector's free stub end. The result gives its name in
`end_component` and its absolute coordinates in `end_stub_mm`. Omit the
name to stop at the last waypoint. Both fields then return null.

The result includes the harness component, connector path, stub end,
absolute points, segment count and measured length in mm. Bends can
shorten the path. The mock estimates length with a 10 mm stub and 5 mm bends.

### `list_routes`

Inspect the top-level harnesses in the active assembly. Each entry gives
the component name, subassembly path, total length and segments. Each
segment includes its ID, sketch segment count, length, raw route type,
type name and bend radius. Wires include names, cutting lengths and both
component and pin references. All lengths are in mm. An empty assembly
returns an empty list. A piping or tubing route has `electrical: false`,
segment IDs only, and the length of its route sketch; `create_route`
builds electrical harnesses only.

### `add_mate`: limit and lock mates

The reply's `mate.name` is the name SOLIDWORKS gave the mate ("Distance1"):
pass it to `edit_mate`, `sweep_mate` or `delete_mate`.

For a mate inside a saved sub-assembly, give its top-level instance name
from `list_components`. Use local names for its parts.

```json
{"subassembly":"Wrist-1","component_a":"Bracket-1","component_b":"Pin-1","mate_type":"distance","distance":30}
```

The tool activates the child, saves it silently and rebuilds the parent.
The save includes any pending edits in that file and affects all instances
that reference it. The active child configuration must match the instance.
The reply's `mate` includes `subassembly`, the path `mated_in`, the new
mate's `name` and its `readback` from the child mate list.

A limit mate is a distance or angle mate with a range: give
`min_distance`/`max_distance` (mm) or `min_angle`/`max_angle` (degrees), and
a `distance` or `angle` between them. SOLIDWORKS names it `LimitDistanceN`
or `LimitAngleN`, and the reply's `limits` reads the range back. A `lock`
mate holds two components together as they stand; it takes the components
only, no entities or faces.

```json
{"component_a": "base-1", "component_b": "arm-1", "entity_a": "Right Plane",
 "entity_b": "Right Plane", "mate_type": "angle", "angle": 30,
 "min_angle": 0, "max_angle": 120}
```

---

### `measure_clearance`

In an active assembly, give `component_a` and either one instance name or
a list in `component_b`. Use names from `list_components`. The result gives
the nearest pair in `components`, the gap in `clearance_mm` and the two
assembly XYZ positions in `point_a_mm` and `point_b_mm`.

A zero gap sets `touching_or_overlapping`. Use `check_interference` to
inspect overlap. When solids overlap there is no unique surface pair, so
both points are null.

```json
{"component_a":"link-1","component_b":["base-1","cover-1"]}
```

---

### `sweep_mate`

Choose a distance or angle mate by `name` from `list_mates`. Give `start`
and `end` in mm or degrees and `steps` from 2 to 100, including both ends.
Angles must be above zero and at most 180 degrees. A negative distance
temporarily flips the mate across all configurations. The dimension changes
in the active configuration. The tool rebuilds after each edit, restores
the original value and flip even on failure and checks the readback.

```json
{"name":"Distance1","start":30,"end":-10,"steps":5,
 "components":["link-1","base-1"],"clearance_pairs":[["link-1","base-1"]]}
```

Omit `components` to check the whole assembly. Otherwise both members of a
collision must be in the list. Optional `clearance_pairs` are measured
independently. Each row in `steps` reports the value, interference count,
pairs and clearances. Contact counts toward `first_collision`, which is
null if no sample collides. Parts that slide on each other touch at every
pose: give `count_contact: false` and only overlaps count (the reply's
`contact_counted` says which was used). A vise jaw swept over 98 mm of
travel on its way showed no collision in eight poses that way, and twelve
touching pairs at each pose without it (measured live). `worst` gives the smallest requested gap, pair,
value and one-based step, or null without measurements. Check `restored`
and `restored_value`. A clear set of samples cannot rule out contact between
poses. Mock mode uses axis-aligned 40 x 30 x 20 mm blocks.

---

### `list_mates`

List the mates of the active assembly: each `name`, `type` (coincident,
concentric, distance, angle, lock...), `alignment`, `flipped`, the
`components` it joins, `distance_mm` or `angle_deg`, `limits` (`min`/`max`
for a limit mate, else null), and `suppressed`.

Give `subassembly` to list a child's mates without saving it. Omit it to
list the active assembly's mates.

---

### `edit_mate`

Change a distance or angle mate's value, or flip a mate to put the component
on the other side. The assembly is rebuilt and the mate read back, with the
components that moved; a change the other mates can't satisfy is put back.

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `name` | `str` | ✅ | — | The mate, e.g. `Distance1` (`list_mates`) |
| `distance_mm` | `float` | — | — | A distance mate's new distance |
| `angle_deg` | `float` | — | — | An angle mate's new angle |
| `flip` | `bool` | — | `false` | Flip the mate |
| `configurations` | `str` or `list[str]` | — | every one | Where a new distance or angle applies: `"all"`, `"this"` (the active configuration) or configuration names. A flip applies to all |

```json
{"name": "Distance1", "distance_mm": 30}
```

A value set for some configurations only gives each its own pose: a mate at
30 mm in `Default` and 60 mm in `PoseB` reopened that way
(`verify_configuration_poses` checks it).

A 15 mm distance mate set to 30 moved the free block 15 mm; a flip put it
30 mm on the other side (measured live).

---

### `delete_mate`

Delete a mate by name. The components stay where they are. The reply lists
the mates left. Give `subassembly` to delete and save inside the child.
This saves any other changes in the same file and rebuilds the parent.

```json
{"name": "Distance1"}
```

---

### `create_mold_cavity`

Cut the intersecting shapes of one or more cores into a mold part. Open
the assembly and use `list_components` to get top-level instance names.
The tool edits the mold part in context and returns to assembly mode.

- `mold_component` names the resolved part to cut.
- `core_components` lists one or more other components.
- `scale_percent` changes each core's linear dimensions uniformly. Use 0
  for the original size or 10 for a 10% increase. Use a finite value above -100.
- `scale_about` is `centroid` (default), `component_origin`, `mold_origin`
  or `coordinate_system`.

The reply includes both component inputs, the Cavity feature name in
`feature`, and `volume_before_mm3`, `volume_after_mm3` and `removed_mm3`.
Check the mold part before retrying if the readback fails.

### `pattern_components_linear` / `pattern_components_circular` / `mirror_components`

Repeat assembly components along a component edge (`count` in all,
`spacing_mm` apart, `reverse` to flip) or round a component edge used as an
axis (`angle_deg`), or mirror them about a plane as copies of the same
parts. Each reply gives every new instance's centre of mass (mm).

```json
{"components": ["bolt-1"], "edge_point_mm": [50, 15, 10], "count": 3, "spacing_mm": 60}
{"components": ["blade-1"], "axis_edge_point_mm": [70, 15, 0], "count": 4}
{"components": ["bracket-1"], "plane": "Right Plane"}
```

---

### `add_explode_step`

Pull components of the active assembly apart for an exploded view: each
step moves the `components` `distance_mm` along an assembly axis (`x`, `y`,
`z`, `-x`, `-y`, `-z`). The exploded view is made on the first step and
shown. The reply reads every step back and how far each component moved.

```json
{"components": ["bracket-2"], "axis": "x", "distance_mm": 30}
```

A block pulled 30 mm along x and then 40 mm along -z moved exactly so, and
the other block stayed put (measured live).

---

### `list_explode_steps` / `delete_explode_step` / `set_exploded`

`list_explode_steps` lists the steps (`name`, `components`, `distance_mm`,
`move_mm`) and whether the view is exploded. `delete_explode_step` deletes
one by `name` (its components move back). `set_exploded` explodes
(`exploded: true`) or collapses the view; positions and mates do not
change. Give `view` to show a particular exploded view; one of another
configuration activates that configuration first.

Every explode reply carries `configuration`, the current `view` (null when
it cannot be told), `views` (this configuration's) and
`views_by_configuration`. The steps are the current view's.

---

### `add_exploded_view`

Add a new, empty exploded view to the active configuration and show it; the
next `add_explode_step` calls fill it. An assembly can hold several views
(a full explode and a partial one), and each configuration has its own
(make configurations of an assembly with `add_configuration`).

Two blocks, measured live: View 1 moved one 30 mm along x, View 2 20 mm
along y, a second configuration's view 40 mm along z; showing View 1 from
the second configuration switched back to Default and moved the block 30 mm
along x again.

---

### `auto_explode`

Explode the active assembly automatically: SOLIDWORKS moves the parts apart
along their mates, with no components or distances to choose. Refused while
the assembly already has explode steps. The reply reads how far each
component moved (`moved_mm`) and which ones did (`moved`); a call that
moves nothing is an error.

Two boxes mated 30 mm apart along z: one moved 33.2 mm along z and the
other stayed put (measured live). On a big assembly SOLIDWORKS strings the
parts out along one line (13 parts spread about 1.6 m in one run); use
`add_explode_step` for a compact layout.

---

### `create_drawing`

Create a new, empty drawing document and make it active.

**Prerequisite:** SolidWorks running

**Parameters:**

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `name` | `str` | ✅ | `` | Name for the new drawing |
| `template` | `str?` | — | `None` | Drawing template file path |
| `model_path` | `str?` | — | `None` | Source model path |
| `sheet_format` | `str?` | — | `None` | Sheet format template |

**Sample call:**

```json
{
  "name": "MCP_Demo_Part"
}
```

---

### `close_model`

Close the active document, saving it first only if asked.

**Prerequisite:** An active open document

**Parameters:**

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `save` | `bool` | — | `False` | Save the model before closing |

**Sample call:**

```json
{}
```

---

### `create_extrusion`

Extrude the sketch you just closed into a solid boss, added to the active part.

**Prerequisite:** Active part with an active sketch (exit sketch first with exit_sketch)

**Parameters:**

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `sketch_name` | `str?` | — | `None` | The sketch to extrude, used or not; left out, the sketch `exit_sketch` closed last. An unknown name is `not_found` and lists the part's sketches |
| `depth` | `float` | ✅ | `` | Extrusion depth in millimeters |
| `direction` | `str` | — | `blind` | Extrusion direction |
| `reverse` | `bool?` | — | `None` | Reverse direction alias |
| `draft_angle` | `float` | — | `0.0` | Draft angle in degrees |
| `reverse_direction` | `bool` | — | `False` | Reverse extrusion direction |
| `both_directions` | `bool` | — | `False` | Extrude in both directions |
| `thin_feature` | `bool` | — | `False` | Create as thin wall feature |
| `thin_thickness` | `float?` | — | `None` | Thickness for thin wall feature in mm |
| `end_condition` | `str` | — | `Blind` | End condition type |
| `merge_result` | `bool` | — | `True` | Merge with existing geometry |

**Sample call:**

```json
{
  "sketch_name": "Sketch1",
  "depth": 25.0
}
```

---

### `create_revolve`

Revolve the sketch you just closed around the centreline drawn in it, adding a solid to the active part.

**Prerequisite:** Active part with an active sketch containing the profile and axis

**Parameters:**

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `sketch_name` | `str` | ✅ | `` | Sketch name to revolve |
| `axis_entity` | `str` | ✅ | `` | Axis entity for the revolve |
| `angle` | `float` | ✅ | `` | Revolve angle in degrees |
| `direction` | `str` | — | `one_direction` | Revolve direction |
| `reverse_direction` | `bool` | — | `False` | Reverse revolve direction |
| `both_directions` | `bool` | — | `False` | Revolve in both directions |
| `thin_feature` | `bool` | — | `False` | Create as thin wall feature |
| `thin_thickness` | `float?` | — | `None` | Thickness for thin wall feature in mm |
| `merge_result` | `bool` | — | `True` | Merge with existing geometry |

**Sample call:**

```json
{
  "sketch_name": "Sketch1",
  "axis_entity": "Line1",
  "angle": 360.0
}
```

---

### `get_dimension`

Read one dimension of the active model by its full name, e.g. "D1@Sketch1".

**Prerequisite:** Active document with named dimensions

**Parameters:**

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `name` | `str?` | — | `None` | Dimension name (e.g., 'D1@Sketch1', 'D1@Boss-Extrude1') |
| `dimension_name` | `str?` | — | `None` | Dimension name alias |

**Sample call:**

```json
{}
```

---

### `set_dimension`

Change one length dimension of the active model, in mm, and rebuild.

**Prerequisite:** Active document with named dimensions

**Parameters:**

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `name` | `str?` | — | `None` | Dimension name (e.g., 'D1@Sketch1', 'D1@Boss-Extrude1') |
| `dimension_name` | `str?` | — | `None` | Dimension name alias |
| `value` | `float` | ✅ | `` | New dimension value in millimeters |
| `units` | `str?` | — | `None` | Units alias |

**Sample call:**

```json
{
  "value": 50.0
}
```

---

### `set_units`

Set the active document's length units: mm, cm, m, in or ft.

**Prerequisite:** Active document

**Parameters:**

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `unit_system` | `str` | ✅ | `` | Linear unit system: mm, cm, m, in, or ft |

**Sample call:**

```json
{
  "unit_system": "in"
}
```

---

### `rename_feature`

Rename a feature in the active model's feature tree.

**Prerequisite:** Active document containing the named feature

**Parameters:**

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `old_name` | `str` | ✅ | `` | Current feature name, e.g. 'Fillet1' |
| `new_name` | `str` | ✅ | `` | New feature name, e.g. 'MountingEdgeFillet' |

**Sample call:**

```json
{
  "old_name": "Fillet1",
  "new_name": "EdgeBreak"
}
```

---

### `select_feature`

Select a feature, sketch, plane or component by name in the active document.

**Prerequisite:** Active document containing the named entity

**Parameters:**

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `feature_name` | `str` | ✅ | `` | Feature, sketch, plane or component name, e.g. 'Boss-Extrude1', 'Sketch1', 'Front Plane' (an '@Part1' suffix is ok) |
| `append` | `bool` | ❌ | `false` | Add to the current selection instead of replacing it |

**Sample call:**

```json
{
  "feature_name": "Boss-Extrude1"
}
```

---

### `select_face_edges`

Select every edge of one face of the active part, ready for `add_fillet` or `add_chamfer` with no edge names.

The edges become the live selection, so a following `add_chamfer` / `add_fillet` with an empty `edge_names` acts on exactly them. Anything that changes the selection in between — including a click in SolidWorks — changes what is used. The response reports the face chosen (`data.face`: centre, normal, area) and each edge (`data.edges`: curve type, endpoints/length or centre/radius), so you can switch to `point` if `side` picked a different face than intended.

**Prerequisite:** Active part document

**Parameters:**

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `point` | `list[float]` | ❌ | `null` | A point on the face, `[x, y, z]` in mm |
| `side` | `str` | ❌ | `null` | `+X`/`-X`/`+Y`/`-Y`/`+Z`/`-Z` or `right`/`left`/`top`/`bottom`/`front`/`back` |
| `plane` | `str` | ❌ | `null` | Reference plane name, e.g. 'Front Plane' |
| `edge_type` | `str` | ❌ | `all` | `all`, `linear` or `circular` |
| `append` | `bool` | ❌ | `false` | Add to the current selection instead of replacing it |

**Sample call** (then chamfer the selected hole rims with `add_chamfer({"distance": 0.5, "edge_names": []})`):

```json
{
  "side": "top",
  "edge_type": "circular"
}
```

---

### `list_faces`

List the faces of the active part with their geometry, to find a described face ("the two bolt holes", "the ring-shaped end face") before acting on it.

Read-only: neither the model nor the selection changes. Each face reports its `surface` (`plane`, `cylinder`, `cone`, `sphere`, `torus`, `other`), `area_mm2`, `box_mm`, `loop_count` (a face with holes in it has 2 or more), `edge_count`, `adjacent_faces`, and the parameters of its surface type: an outward `normal` for a plane; `axis_point_mm`, `axis`, `radius_mm` and `convexity` (`internal` for a hole or bore, `external` for a shaft or boss) for a cylinder; `axis_point_mm`, `axis`, `radius_mm` and `half_angle_deg` for a cone. Unreadable values are `null`.

`point_on_face_mm` is a point on the face itself, never in a hole (`point_source: "tessellation"`; `"box_center"` marks a fallback that may sit on an edge). Pass it as the `point` of `select_face_edges` or as an `add_mate` face point — not as an `add_fillet` `'face:x,y,z'` spec, which takes metres. `face_id` names the same face in later calls and after rebuilds. `groups` collects faces of the same type and size, for example `"2 internal cylinders, radius 4 mm, axis [0, 1, 0]"`.

**Prerequisite:** Active part document

**Parameters:**

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `surface_type` | `list[str]` or `str` | ❌ | `null` | Keep only these types, e.g. `["cylinder"]` |
| `min_area_mm2` | `float` | ❌ | `null` | Keep only faces at least this large |
| `limit` | `int` | ❌ | `200` | Return at most this many faces; `truncated` says when more matched |

**Sample call** (the holes and shafts of the part):

```json
{
  "surface_type": ["cylinder"]
}
```

---

### `rebuild_model`

Rebuild the active model and report each feature that fails, with the reason and a fix.

**Prerequisite:** Active document

**Parameters:**

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `top_level_only` | `bool` | ❌ | `false` | Rebuild only the top level of an assembly |

**Sample call:**

```json
{}
```

**Sample error response (abridged):**

```json
{
  "status": "error",
  "message": "Rebuild left 1 feature error(s): Boss-Extrude2. See data.errors for each cause and hint.",
  "data": {
    "error_count": 1,
    "errors": [
      {
        "feature": "Boss-Extrude2",
        "type": "Extrusion",
        "code": 1,
        "code_name": "swFeatureErrorUnknown",
        "severity": "error",
        "parents": [{"name": "Sketch2", "type": "ProfileFeature", "segment_count": 0}],
        "hint": "Parent sketch 'Sketch2' has no geometry. Add a closed profile to it (or delete this feature)."
      }
    ]
  }
}
```

---

### `create_reference_point`

Add a reference point on an edge (at a distance or percentage along it) or at the centre of a face.

**Prerequisite:** Active part with the target edge/face

**Parameters:**

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `mode` | `str` | ✅ | `` | `along_curve` or `face_center` |
| `x` | `float` | ✅ | `` | X of a point on the target edge/face, in mm |
| `y` | `float` | ✅ | `` | Y of a point on the target edge/face, in mm |
| `z` | `float` | ✅ | `` | Z of a point on the target edge/face, in mm |
| `distance` | `float?` | — | `None` | along_curve only: offset from the edge start in mm |
| `percent` | `float?` | — | `None` | along_curve only: 0–100 of the edge length |

**Sample call:**

```json
{
  "mode": "along_curve",
  "x": 25, "y": 0, "z": 10,
  "percent": 50
}
```

---

### `add_bounding_box`

Add a bounding box around the active part's bodies (Insert > Reference
Geometry > Bounding Box). Left without a `plane`, SOLIDWORKS fits the
smallest box; with one (`"Top Plane"`, or just `"Top"`), the box sits square
to it. The box's length, width, thickness and volume become configuration
properties ("Total Bounding Box Length" and so on) that update with the
model; the tool reads them back. A part holds one box: delete it with
`delete_feature` to fit another. A 40 x 10 x 5 mm bar turned 30 degrees reads
40 x 10 x 5 best fit and 39.64 x 28.66 x 5 square to Top Plane.

**Prerequisite:** Active part with a solid body

```json
{}
```

```json
{"plane": "Top Plane", "include_hidden_bodies": false, "include_surfaces": false}
```

---
