"""One-off: docs and skill for surfacing-full-benchmark-gaps."""
from pathlib import Path


def patch(path: str, pairs: list[tuple[str, str]]) -> None:
    p = Path(path)
    t = p.read_text(encoding="utf-8")
    for old, new in pairs:
        assert t.count(old) == 1, (path, old[:70], t.count(old))
        t = t.replace(old, new, 1)
    p.write_text(t, encoding="utf-8")


# -- pitfall #53 ---------------------------------------------------------------
patch("docs/agents/com-api-pitfalls.md", [
    ('''  the part with the inverse of `ISketch.ModelToSketchTransform` (on the Top
  plane sketch y is part -z).

## Adapter wiring traps''', '''  the part with the inverse of `ISketch.ModelToSketchTransform` (on the Top
  plane sketch y is part -z).

From the full surfacing benchmark (2026-11-23, `surfacing-full-benchmark-gaps`):

- **Ruled surface: edges on mark 4, plane on mark 1, then fix it by
  definition.** `InsertRuledSurfaceFromEdge2` builds nothing with the edges
  on marks 0-2 or with vector input. It ignores its angle, length and flip
  arguments and takes the type 0-based (2 = tapered) while
  `IRuledSurfaceFeatureData.Type` is 1-based (`swRuledSurfaceType_e`). Set
  `Type`, `Distance` and `Angle` afterwards with `AccessSelections` +
  `ModifyDefinition` (it works here); `180 + angle` sends the band to the
  other side of the edge.
- **Delete Hole closes holes that cross a face seam.**
  `IModelDoc2.InsertDeleteHole()` with an edge of each hole selected (mark 0)
  grows the body's own faces across the hole; it returns None but builds.
  `untrim_surface` cannot, because a hole cut across a seam is a notch in
  each face, not a hole.
- **Boundary-surface end conditions cannot be set through the API.**
  The recorder shows how SOLIDWORKS stores them: curve i of direction d is
  selected with mark `d_bit | (i + 1) << 13`, its tangency face with
  `| 256`, its direction-vector plane with `| 128`, then
  `SetNetBlendCurveData(dir, i, swBoundaryBossTangencyType_e, signed draft,
  length, apply_all)` (a negative draft is reversed), `SetNetBlendDirectionData`
  for both directions and `InsertNetBlend2`. Alignment is not recorded.
  From an out-of-process client every variant (late bound, typed wrapper,
  VT_I2 integers) builds the surface without the conditions. Run inside
  SOLIDWORKS (`RunMacro2`) the edge's curvature to face applies but the
  direction vector's draft and length do not. `IBoundaryBossFeatureData`
  getters read real values only after `AccessSelections`, and
  `ModifyDefinition` succeeds only on a surface built in the GUI. Selecting a
  single sketch segment for `InsertNetBlend` crashed SOLIDWORKS 2025 once;
  select whole sketches.
- **Fill options.** `InsertFillSurface2(1, options, None, controls, None,
  None)`: `options` bit 1 optimizes (`swFeatureFillSurfaceOptions_e`);
  `controls` is a `VT_ARRAY | VT_I4` of `swContactType_e` (contact 0,
  tangent 1, curvature 2), one per edge.
- **Cavity volume.** `IModeler.CreateBodyFromBox3`'s first point is the
  centre of the box's **base** face; the box rises `height` along the axis.
  Intersect with `IBody2.Operations2(15901, box, byref int)`. Suppressing the
  Shell (to get the unshelled solid) silently does nothing while a feature
  editor is open in SOLIDWORKS; check `IsSuppressed` afterwards.
- **`ISketchSegment.ConstructionGeometry` is a property** (read it without
  calling). A revolve's `GetFirstDisplayDimension` chain repeats its
  sketch's dimensions.

## Adapter wiring traps'''),
    ('''  currently have to author it inside SolidWorks (`Tools -> Macro -> New`, or Edit + Save
  in the VBA IDE). Generating one from source text is an open gap.''', '''  currently have to author it inside SolidWorks (`Tools -> Macro -> New`, or Edit + Save
  in the VBA IDE). A text macro does run when it is saved as **`.swb`** (legacy
  SolidWorks Basic: `Sub main()` with `Application.SldWorks`, no `Attribute`
  lines), passing `""` as `ModuleName` (2026-11-23, SW 2025).
  `spikes/surfacing/benchmark/read_swp.py` prints the VBA source of a recorded `.swp`.'''),
])

# -- surfacing catalog -------------------------------------------------------------
C = "docs/user-guide/tool-catalog/surfacing.md"
patch(C, [
    ("**Total tools in this category: 25**", "**Total tools in this category: 29**"),
    ('''Build a boundary surface between curves in one or two directions (two curves in all, at least).

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `direction1` | list of strings | ✅ | Curves in direction 1, in order |
| `direction2` | list of strings | | Curves that cross them, in order |
''', '''Build a boundary surface between curves in one or two directions (two curves in all, at least). A curve is a sketch or curve name, or a model edge given as a point on it. Put a lone sketch curve in a sketch of its own.

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `direction1` | list of names or `[x, y, z]` | ✅ | Curves in direction 1, in order |
| `direction2` | list of names or `[x, y, z]` | | Curves that cross them, in order |
| `end_conditions` | list of `none`, `direction_vector`, `normal_to_profile`, `tangency_to_face`, `curvature_to_face` | | Only `none` is built |

End conditions (tangency or curvature to a face, a draft from a direction vector, tangent lengths) cannot be set through the SOLIDWORKS API: it ignores them on features it did not build in its own window. Asking for one is an error. Build the surface, then edit the Boundary-Surface feature in SOLIDWORKS to set them.
'''),
    ('''Patch a closed loop of edges, picked by a point on each.

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `edge_points_mm` | list of `[x, y, z]` | ✅ | A point on each edge of the loop |
''', '''Patch a closed loop of edges, picked by a point on each.

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `edge_points_mm` | list of `[x, y, z]` | ✅ | | A point on each edge of the loop |
| `curvature_control` | `contact` \\| `tangent` \\| `curvature` | | `contact` | How the patch meets the faces, on every edge |
| `optimize_surface` | bool | | false | A simpler, smoother patch |
'''),
])
p = Path(C)
p.write_text(p.read_text(encoding="utf-8").rstrip() + '''

---

### `get_sketch_geometry`

Read a sketch's plane and every segment. Read-only.

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `sketch_name` | string | ✅ | The sketch to read |

**Returns:** `plane` (`origin_mm`, `x_axis`, `y_axis`), `is_3d`, `fully_defined`, `segments` (each `index`, `kind` (`line`, `arc`, `ellipse`, `spline`, `other`), `construction`, `length_mm`, `start`/`end`; arcs add `center` and `radius_mm`, ellipses `center`, `major_point` and `minor_point`, splines `fit_points`; every point has `sketch_mm` and `part_mm`) and `count`.

---

### `create_ruled_surface`

A ruled surface from model edges (Insert > Surface > Ruled Surface), e.g. a flange tapered from a rim.

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `edge_points_mm` | list of `[x, y, z]` | ✅ | | A point on each edge |
| `ruled_type` | `tangent_to_surface` \\| `normal_to_surface` \\| `tapered_to_vector` \\| `perpendicular_to_vector` \\| `sweep` | ✅ | | How the surface leaves the edges |
| `distance_mm` | number | ✅ | | How far it runs |
| `reference_plane` | string | | | The vector's plane (tapered and perpendicular) |
| `angle_deg` | number | | 0 | Tapered: angle to the plane's normal (0 to 180) |
| `flip` | bool | | false | The other side of the edge |

Check which way it went with `list_edges` on the new body: the far edge should lie where you expect.

---

### `delete_hole`

Close holes in a surface body so no trace is left; the body's faces grow across each hole, also across a seam between faces (`untrim_surface` cannot).

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `edge_points_mm` | list of `[x, y, z]` | ✅ | A point on one edge of each hole |

---

### `measure_cavity_volume`

The inside of a shelled part below and above a level, e.g. fluid up to a fill line. Read-only; the Shell is suppressed for the measurement and restored.

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `level_mm` | number | ✅ | | The level, along `axis` |
| `axis` | `x` \\| `y` \\| `z` | | `y` | The part axis that points up |

**Returns:** `below_mm3`, `above_mm3`, `total_mm3`, `level_mm`, `axis`, `shell_feature`. The part needs exactly one Shell feature. For mass, multiply `below_mm3` by the density (water: 0.001 g/mm³).
''', encoding="utf-8")

# -- sketching and modeling catalogs -------------------------------------------------
S = Path("docs/user-guide/tool-catalog/sketching.md")
s = S.read_text(encoding="utf-8")
print("sketching mentions add_arc:", "### `add_arc`" in s, "add_ellipse:", "### `add_ellipse`" in s)

# -- skill -----------------------------------------------------------------------
patch("src/solidworks_mcp/skills/solidworks-mcp/SKILL.md", [
    ('''  `create_lofted_surface` (profiles in order), `create_boundary_surface`
  (curves in direction 1, optional crossing curves in direction 2).''', '''  `create_lofted_surface` (profiles in order), `create_boundary_surface`
  (curves in direction 1, optional crossing curves in direction 2; a curve
  is a sketch name or a model edge by a point), `create_ruled_surface`
  (a band from model edges; `tapered_to_vector` with a plane and an angle
  makes a draft flange, `flip` sends it the other way).
- Boundary-surface end conditions (tangency or curvature to a face, a draft
  from a plane, tangent lengths) cannot be set through the API. When a task
  needs them, build the surface with none, then say the condition has to be
  set in SOLIDWORKS; do not report the unconditioned area as the answer.'''),
    ('''  volume), `create_filled_surface` (patch a loop of edges),''', '''  volume), `create_filled_surface` (patch a loop of edges;
  `curvature_control` contact, tangent or curvature, and
  `optimize_surface`), `delete_hole` (close a hole so no trace is left, even
  across a face seam, where `untrim_surface` fails),'''),
    ('''  `list_edges` gives each edge's ends, midpoint, true length and whether it
  is open.''', '''  `list_edges` gives each edge's ends, midpoint, true length and whether it
  is open. `get_sketch_geometry` reads a given sketch (spline fit points,
  arc centres, ellipse axes, which lines are construction lines) so curves
  can be rebuilt from it. `measure_cavity_volume` gives the volume inside a
  shelled part below a fill level (and the air above it).'''),
])
print("ok")
