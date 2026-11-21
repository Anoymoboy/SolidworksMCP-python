"""One-off: phase 3 docs (catalog page, index, coverage rows, skill, pitfall, design)."""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

CATALOG = """
---

### `move_face`

Offset, translate or rotate faces of a solid or surface; neighbour faces stretch to follow.

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `face_points_mm` | list of `[x, y, z]` | ✅ | | A point on each face |
| `move_type` | `offset` \\| `translate` \\| `rotate` | | `offset` | How to move |
| `distance_mm` | number | offset | | Along the normal; negative moves into the body |
| `translate_mm` | `[dx, dy, dz]` | translate | | The move |
| `origin_mm` | `[x, y, z]` | rotate | | The point to turn about |
| `angles_deg` | `[about x, about y, about z]` | rotate | | The turn |

---

### `delete_face`

Delete faces. `delete` leaves an open surface body; `delete_and_patch` extends the neighbouring faces to close the gap (it removes a fillet and gives back the sharp corner); `delete_and_fill` fills the gap.

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `face_points_mm` | list of `[x, y, z]` | ✅ | | A point on each face |
| `mode` | `delete` \\| `delete_and_patch` \\| `delete_and_fill` | | `delete` | What happens to the gap |

---

### `add_surface_fillet`

Fillet surfaces: a constant radius on edges of one surface body, or a face fillet between two face sets (it trims and joins them). For edges of a solid use [`add_fillet`](modeling.md).

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `radius_mm` | number | ✅ | Radius |
| `edge_points_mm` | list of `[x, y, z]` | one of | Edges of a surface body |
| `face1_points_mm`, `face2_points_mm` | lists of `[x, y, z]` | one of | The two face sets |
| `side_point_mm` | `[x, y, z]` | | A point in the corner where the fillet goes (face fillet) |

Without `side_point_mm` SOLIDWORKS picks the corner. With it the server tries each side and keeps the one whose round passes nearest the point.

---

### `cut_with_surface`

Cut the part's solid bodies with a surface body or plane that crosses them.

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `surface_name` | string | ✅ | | Surface body or plane |
| `flip` | bool | | false | Keep the other side |
"""

SKILL_OLD = """- Before knitting into a solid or filling a volume, check"""
SKILL_NEW = """- **Faces and fillets:** `move_face` (offset, translate or rotate faces of
  a solid or surface), `delete_face` (`delete_and_patch` removes a fillet),
  `add_surface_fillet` (edges of one surface body, or a face fillet between
  two face sets, with `side_point_mm` in the corner you want),
  `cut_with_surface` (a surface or plane cuts the solids).
- Before knitting into a solid or filling a volume, check"""

PITFALL_ANCHOR = """- **Untrim needs a distance for outer edges.**"""
PITFALL_NEW = """- **Move Face without references.** `InsertMoveFace3` with
  `TranslationParams` (dx, dy, dz in metres) or `RotationParams` (origin,
  then angles about x, y, z in radians) needs no direction or axis
  selection. A translate by `Distance` with no direction reference builds
  nothing.
- **A face fillet's side is set after it is built.**
  `ISimpleFilletFeatureData2.ReverseFaceNormal(set)` is a property with an
  index: set it with `InvokeTypes(53, 0, 4, (24, 0), ((3, 1), (11, 1)), set,
  value)`. At creation it is ignored; through `GetDefinition`,
  `AccessSelections` and `ModifyDefinition` it works, but which pair gives
  which corner depends on the faces and some pairs fail. `add_surface_fillet`
  tries every pair and keeps the round nearest a point the caller gives.
"""


def main() -> None:
    page = ROOT / "docs/user-guide/tool-catalog/surfacing.md"
    text = page.read_text(encoding="utf-8")
    text = text.replace("**Total tools in this category: 18**", "**Total tools in this category: 22**")
    text = text.replace(
        "knit, fill, trim, untrim, extend and offset them, and thicken or knit them into solids.",
        "knit, fill, trim, untrim, extend and offset them, and thicken or knit them into solids; move, delete and fillet faces, and cut solids with a surface.",
    )
    marker = "\n---\n\n### `list_surface_bodies`"
    page.write_text(text.replace(marker, CATALOG + marker), encoding="utf-8")

    index = ROOT / "docs/user-guide/tool-catalog/index.md"
    text = index.read_text(encoding="utf-8")
    text = text.replace(
        "| [Surfacing Tools](surfacing.md) | 18 |", "| [Surfacing Tools](surfacing.md) | 22 |"
    )
    text = text.replace(
        "knit (into solids), trim, untrim, extend and thicken; surface bodies listed with their open edges. |",
        "knit (into solids), trim, untrim, extend and thicken; move, delete and fillet faces; cut with a surface; surface bodies listed with their open edges. |",
    )
    index.write_text(text, encoding="utf-8")

    coverage = ROOT / "docs/planning/solidworks-api-coverage.md"
    text = coverage.read_text(encoding="utf-8")
    text = text.replace(
        "| `InsertCutSurface` | **Missing** (Low) | Surface cut |",
        "| `InsertCutSurface` | Implemented | `cut_with_surface` (a surface body or plane cuts the solids) |",
    )
    text = text.replace(
        "| Reference curves | Implemented |",
        "| Face edits | Implemented | `move_face` (`InsertMoveFace3`: offset, translate by `TranslationParams`, rotate by `RotationParams`), `delete_face` (`InsertDeleteFace2`: delete, patch, fill), `add_surface_fillet` (`FeatureFillet3` on surface edges; face fillets through `ISimpleFilletFeatureData2`, side by `ReverseFaceNormal` + `ModifyDefinition`) |\n| Reference curves | Implemented |",
    )
    coverage.write_text(text, encoding="utf-8")

    skill = ROOT / "src/solidworks_mcp/skills/solidworks-mcp/SKILL.md"
    text = skill.read_text(encoding="utf-8")
    assert SKILL_OLD in text
    skill.write_text(text.replace(SKILL_OLD, SKILL_NEW, 1), encoding="utf-8")

    pitfalls = ROOT / "docs/agents/com-api-pitfalls.md"
    text = pitfalls.read_text(encoding="utf-8")
    assert PITFALL_ANCHOR in text
    pitfalls.write_text(text.replace(PITFALL_ANCHOR, PITFALL_NEW + PITFALL_ANCHOR, 1), encoding="utf-8")

    design = ROOT / "openspec/changes/add-surfacing/design.md"
    text = design.read_text(encoding="utf-8")
    text = text.replace(
        "  `TrimAndAttachSurfaces`, `CreateFeature`. Which side the fillet takes\n  is probed in phase 3.",
        "  `TrimAndAttachSurfaces`, `CreateFeature`. The side is set afterwards:\n"
        "  `ReverseFaceNormal(1|2)` through `ModifyDefinition` (ignored at\n"
        "  creation); with a side point every pair is tried and the round\n"
        "  nearest the point kept.\n"
        "- Move face without references: translate by `TranslationParams`,\n"
        "  rotate by `RotationParams` (origin + angles).\n"
        "- Cut with surface: `InsertCutSurface(flip, 0, True, False, bodies,\n"
        "  error)` with the surface or plane selected; a block cut at mid\n"
        "  height kept 12000 of 24000 mm³.",
    )
    design.write_text(text, encoding="utf-8")


if __name__ == "__main__":
    main()
