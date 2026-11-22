"""One-off: docs and skill for surfacing-benchmark-gaps."""
from pathlib import Path


def patch(path: str, pairs: list[tuple[str, str]]) -> None:
    p = Path(path)
    t = p.read_text(encoding="utf-8")
    for old, new in pairs:
        assert old in t, (path, old[:60])
        t = t.replace(old, new, 1)
    p.write_text(t, encoding="utf-8")


patch("docs/user-guide/tool-catalog/surfacing.md", [
    ("move, delete and fillet faces, and cut solids with a surface.",
     "move, delete and fillet faces, cut solids with a surface, and mirror surface bodies. `list_edges` reads every edge's ends and length, and `trace_sketch_picture` turns a sketch picture's outline into points."),
    ("**Total tools in this category: 22**", "**Total tools in this category: 25**"),
    ("""Sweep a profile along a path as a surface. The profile may be open; the path is a sketch, a helix or a curve, and the profile must meet it at its start.

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `profile` | string | ✅ | The profile sketch |
| `path` | string | ✅ | The path |
""", """Sweep a profile along a path as a surface. The profile may be open; the path is a sketch, a helix or a curve, and the profile must meet it at its start. Guides steer the profile's ends: sketches or curves, or model edges picked by a point.

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `profile` | string | ✅ | | The profile sketch |
| `path` | string | ✅ | | The path |
| `guide_curves` | list of strings | | | Guide sketches or curves |
| `guide_edge_points_mm` | list of `[x, y, z]` | | | A point on each model edge used as a guide |
| `orientation` | `follow_path` \\| `keep_normal_constant` \\| `follow_path_and_first_guide` \\| `follow_first_and_second_guide` | | `follow_path` | How the profile turns; `keep_normal_constant` keeps it parallel to its own plane |

A side wall hanging from a surface's edge: profile a line from the edge's end down to the floor, path along the floor, the edge as a guide, `keep_normal_constant`.
"""),
    ("""| `side_point_mm` | `[x, y, z]` | | A point in the corner where the fillet goes (face fillet) |
""", """| `side_point_mm` | `[x, y, z]` | | A point in the corner where the fillet goes (face fillet) |
| `profile` | `circular` \\| `curvature_continuous` \\| `conic_rho` | | Cross-section; default `circular` |
| `rho` | number | | Conic rho, 0 to 1 exclusive (`conic_rho` only) |
"""),
    ("Without `side_point_mm` SOLIDWORKS picks the corner. With it the server tries each side and keeps the one whose round passes nearest the point.",
     "Without `side_point_mm` SOLIDWORKS picks the corner. With it the server tries each side and keeps the one whose round passes nearest the point. If a face fillet between two separate surfaces builds nothing, knit them with `knit_surfaces` and fillet the shared edge with `edge_points_mm`."),
])

p = Path("docs/user-guide/tool-catalog/surfacing.md")
p.write_text(p.read_text(encoding="utf-8").rstrip() + """

---

### `list_edges`

List the edges of the part's solid and surface bodies with their geometry. Read-only.

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `body` | string | | | Only this body |
| `open_only` | bool | | false | Only edges used by one face |
| `samples` | integer | | 0 | Points along each edge (up to 200) |
| `limit` | integer | | 200 | Most edges returned |

**Returns:** `edges` (each `index`, `body`, `body_kind` (`solid` or `surface`), `curve` (`line`, `circle`, `other`), `start_mm`, `mid_mm`, `end_mm`, `length_mm` (the true length), `open`, and `samples_mm` with `samples`), `edge_count`, `returned`, `truncated`.

---

### `mirror_surface`

Mirror surface bodies about a plane. With `knit` the copy joins the original into one body, so a half shell mirrored on its open seam becomes whole.

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `surface_names` | list of strings | ✅ | | Surface bodies to mirror |
| `mirror_plane` | string | ✅ | | Plane, e.g. `Front Plane` |
| `knit` | bool | | true | Knit the copy to the original |

---

### `trace_sketch_picture`

Trace the outline of a sketch picture's dark pixels into points, in the sketch's mm and in part mm. Read-only. Pass `points_sketch_mm` to `add_spline` in a sketch on the same plane.

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `sketch_name` | string | ✅ | | The sketch holding the picture |
| `side` | `bottom` \\| `top` \\| `left` \\| `right` | | `bottom` | Which outline: `bottom` is each pixel column's lowest dark pixel |
| `threshold` | integer | | 600 | A pixel is ink when R+G+B is below this (of 765) |
| `pixel_box` | `[col0, row0, col1, row1]` | | | Only look here (row 0 at the top) |
| `max_points` | integer | | 60 | Most points returned |
| `picture_index` | integer | | 0 | Which picture in the sketch |

**Returns:** `pixels`, `size_mm`, `mm_per_pixel`, `pixel_points`, `points_sketch_mm`, `points_mm`, `count`. Check the ends against known geometry: a trace is accurate to about one pixel (`mm_per_pixel`).
""", encoding="utf-8")

patch("src/solidworks_mcp/skills/solidworks-mcp/SKILL.md", [
    ("""  edges picked by points), `create_swept_surface` (profile + path),""",
     """  edges picked by points), `create_swept_surface` (profile + path; guide
  curves or model edges as guides, and `orientation`),"""),
    ("""  two face sets, with a side point in the corner you want),
  `cut_with_surface` (a surface or plane cuts the solids).""",
     """  two face sets, with a side point in the corner you want; `profile`
  `curvature_continuous` or `conic_rho`), `cut_with_surface` (a surface or
  plane cuts the solids), `mirror_surface` (with `knit` a half shell
  mirrored on its seam becomes one body).
- **Read the geometry:** `list_faces` covers surface bodies too (each face
  has `body`, `body_kind` and `area_mm2`, so one face's area can be read);
  `list_edges` gives each edge's ends, midpoint, true length and whether it
  is open. A shape given only as a picture in a sketch:
  `trace_sketch_picture`, then `add_spline` through `points_sketch_mm` in a
  sketch on the same plane; check the traced ends against known edges.
- A face fillet between two separate surfaces may build nothing: knit them,
  then fillet the shared edge with `edge_points_mm`.
- `create_planar_surface` can't close a loop of edges with a sketch line.
  When openings share a missing edge (a bottom and a back), make oversized
  planar or extruded caps, then `trim_surface` with `mutual_surfaces` and a
  point inside each piece to keep; the result is one closed body for
  `thicken_surface` with `fill_volume`."""),
])

patch("docs/agents/com-api-pitfalls.md", [])
print("ok")
