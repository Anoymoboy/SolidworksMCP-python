"""One-off: phase 2 docs (catalog page, index, coverage rows, skill, pitfall)."""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

CATALOG = """
---

### `knit_surfaces`

Knit surface bodies that share edges into one body, or into a solid when they close a volume.

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `surface_names` | list of strings | ✅ | | Two or more surface bodies |
| `create_solid` | bool | | false | Make a solid (the set must close with no gaps) |
| `merge_entities` | bool | | true | Merge faces on one surface |
| `gap_tolerance_mm` | number | | 0.0025 | Largest gap knitted closed |

A solid shows up in `solid_bodies` with its `volume_mm3`; the surfaces are absorbed.

---

### `create_filled_surface`

Patch a closed loop of edges, picked by a point on each.

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `edge_points_mm` | list of `[x, y, z]` | ✅ | A point on each edge of the loop |

---

### `thicken_surface`

Thicken a surface body into a solid, or fill the volume a closed surface body encloses.

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `surface_name` | string | ✅ | | The surface body |
| `thickness_mm` | number | unless `fill_volume` | 0 | Thickness |
| `side` | `side1` \\| `side2` \\| `both` | | `side1` | Where the material goes |
| `fill_volume` | bool | | false | Fill a closed body's volume |
| `merge_result` | bool | | true | Merge with touching solids |

---

### `trim_surface`

Trim surfaces where they cross, keeping (or removing) the pieces picked by a point on each.

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `pieces_mm` | list of `[x, y, z]` | ✅ | | A point on each piece |
| `trim_tool` | string | one of | | Standard trim: a surface body, plane or sketch |
| `mutual_surfaces` | list of strings | one of | | Mutual trim: two or more surface bodies |
| `keep_pieces` | bool | | true | False removes the picked pieces |

The server turns the view to face each piece before it picks it, as SolidWorks picks pieces on screen. A point off every face is an `invalid_input` error naming the nearest distance.

---

### `untrim_surface`

Untrim a surface face: `internal` closes its holes; `external` or `all` grow its outer edges by `distance_pct` of its natural size (0 leaves them).

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `face_point_mm` | `[x, y, z]` | ✅ | | A point on the face |
| `edges` | `all` \\| `internal` \\| `external` | | `all` | Which edges |
| `distance_pct` | number 0-100 | | 0 | How far outer edges grow |
| `merge_result` | bool | | true | Replace the original surface |

---

### `extend_surface`

Extend edges of a surface by a distance: the edges picked by points, or every edge of a face.

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `distance_mm` | number | ✅ | | How far |
| `edge_points_mm` | list of `[x, y, z]` | one of | | A point on each edge |
| `face_point_mm` | `[x, y, z]` | one of | | A point on a face: all its edges |
| `extend_type` | `same_surface` \\| `linear` | | `same_surface` | Follow the surface, or go straight |

---

### `offset_surface`

Offset faces of a solid or surface into a new surface body; 0 copies them.

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `face_points_mm` | list of `[x, y, z]` | ✅ | | A point on each face |
| `distance_mm` | number | ✅ | | Offset (0 or more) |
| `reverse` | bool | | false | The other side |
"""

SKILL_OLD = """- Faces and edges are picked by a point **on** them in mm (within 0.01 mm);
  find points with `list_faces`.
"""
SKILL_NEW = """- **Edit surfaces:** `knit_surfaces` (with `create_solid` when they close a
  volume), `create_filled_surface` (patch a loop of edges),
  `thicken_surface` (`side1`, `side2`, `both`, or `fill_volume` for a closed
  body), `trim_surface` (`trim_tool` or `mutual_surfaces`, plus a point on
  each piece to keep, or to remove with `keep_pieces` false),
  `untrim_surface` (`internal` closes holes; outer edges need a
  `distance_pct`), `extend_surface`, `offset_surface`.
- Before knitting into a solid or filling a volume, check
  `list_surface_bodies`: the set must have no open edges.
- Faces and edges are picked by a point **on** them in mm (within 0.01 mm);
  find points with `list_faces`.
"""

PITFALL_OLD = """- **Trim pieces are picked by point.** Select the tool, call
  `PreTrimSurface`, then `SelectByID2("", "SURFACEBODY", x, y, z, True, 0,
  null, 0)` on a point of each piece, then `PostTrimSurface`. The pick
  returns False and still counts. `GetPreTrimmedBodies` returns nothing."""
PITFALL_NEW = """- **Trim pieces are picked on screen.** Select the tool, call
  `PreTrimSurface`, then `SelectByID2("", "SURFACEBODY", x, y, z, True, 0,
  null, 0)` on a point of each piece, then `PostTrimSurface`. The pick is a
  screen pick: in a view where the point is hidden or edge-on, SOLIDWORKS
  keeps its default piece and builds nothing or the wrong half. Turn to the
  standard view facing the piece's face first (`ISurface.EvaluateAtPoint`'s
  first three values are the normal). The pick returns False and still
  counts. Selecting the bodies `GetPreTrimmedBodies` returns is ignored, and
  `SelectByRay` selects the original body, not the piece.
- **Knit into a solid needs a second step.** `InsertSewRefSurface`'s
  `TryToFormSolid` is ignored: the knit stays a closed surface. Set
  `UseTryToFormSolid` on its `ISurfaceKnitFeatureData` (after
  `AccessSelections(model, null)`) and `ModifyDefinition(data, model,
  null)`; a 20 mm box became an 8000 mm³ solid. Both nulls must be
  `VT_DISPATCH` nulls.
- **Untrim needs a distance for outer edges.** `InsertUntrimSurface2` with
  `Distance` 0 closes holes (internal edges) but builds nothing for outer
  edges; `Distance` is a percentage of the face's natural size."""


def main() -> None:
    page = ROOT / "docs/user-guide/tool-catalog/surfacing.md"
    text = page.read_text(encoding="utf-8")
    text = text.replace("**Total tools in this category: 11**", "**Total tools in this category: 18**")
    text = text.replace(
        "Build surface bodies and the curves they hang on: splines and 3D curves in space, then extruded, revolved, planar, swept, lofted and boundary surfaces.",
        "Build surface bodies and the curves they hang on: splines and 3D curves in space, then extruded, revolved, planar, swept, lofted and boundary surfaces; knit, fill, trim, untrim, extend and offset them, and thicken or knit them into solids.",
    )
    marker = "\n---\n\n### `list_surface_bodies`"
    text = text.replace(marker, CATALOG + marker)
    page.write_text(text, encoding="utf-8")

    index = ROOT / "docs/user-guide/tool-catalog/index.md"
    text = index.read_text(encoding="utf-8")
    text = text.replace(
        "| [Surfacing Tools](surfacing.md) | 11 | Splines in 3D sketches, curves through XYZ points, projected and composite curves, helixes, and extruded, revolved, planar, swept, lofted and boundary surfaces, each reported with its area; surface bodies listed with their open edges. |",
        "| [Surfacing Tools](surfacing.md) | 18 | Splines in 3D sketches, curves through XYZ points, projected and composite curves, helixes; extruded, revolved, planar, swept, lofted, boundary, filled and offset surfaces, each reported with its area; knit (into solids), trim, untrim, extend and thicken; surface bodies listed with their open edges. |",
    )
    index.write_text(text, encoding="utf-8")

    coverage = ROOT / "docs/planning/solidworks-api-coverage.md"
    text = coverage.read_text(encoding="utf-8")
    text = text.replace(
        "| `InsertThicken` | **Missing** (Medium) | Thicken a surface |",
        "| Thicken (`FeatureBossThicken`) | Implemented | `thicken_surface` (side 1, side 2, both, fill volume) |",
    )
    text = text.replace(
        "| Reference curves | Implemented |",
        "| Surface edits | Implemented | `knit_surfaces` (`InsertSewRefSurface`, solid via `ISurfaceKnitFeatureData.UseTryToFormSolid`), `create_filled_surface` (`InsertFillSurface2`), `trim_surface` (`PreTrimSurface` / `PostTrimSurface`, standard and mutual), `untrim_surface` (`InsertUntrimSurface2`), `extend_surface` (`InsertExtendSurface`), `offset_surface` (`InsertOffsetSurface`) |\n| Reference curves | Implemented |",
    )
    coverage.write_text(text, encoding="utf-8")

    skill = ROOT / "src/solidworks_mcp/skills/solidworks-mcp/SKILL.md"
    text = skill.read_text(encoding="utf-8")
    assert SKILL_OLD in text
    skill.write_text(text.replace(SKILL_OLD, SKILL_NEW), encoding="utf-8")

    pitfalls = ROOT / "docs/agents/com-api-pitfalls.md"
    text = pitfalls.read_text(encoding="utf-8")
    assert PITFALL_OLD in text
    pitfalls.write_text(text.replace(PITFALL_OLD, PITFALL_NEW), encoding="utf-8")


if __name__ == "__main__":
    main()
