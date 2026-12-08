# tools/geometry-analysis Specification

## Purpose
Draft and wall-thickness checks of a part, face by face.

## Requirements

### Requirement: Draft per face against a pull direction
`analyze_geometry` with `analysis_type` `draft` and a `pull_direction`
SHALL read every face's outward normals from its tessellation and return,
per face, `draft_min_deg` and `draft_max_deg` (`asin(normal . pull)`) and a
class: `straddle` when it reaches `min_draft_deg` on both sides,
`positive` or `negative` when it reaches it on one side everywhere, else
`requires_draft`; plus `counts` per class and `faces_requiring_draft`. A
draft without `pull_direction` SHALL be refused as invalid input.

#### Scenario: A drafted block with an undrafted hole
- **WHEN** a 40 x 30 x 20 mm block with a 10 mm hole, its four walls drafted
  5 degrees about the base, is analyzed against +Y with a 1 degree minimum
- **THEN** the top is positive at 90, the base and the four walls negative
  (the walls at -5), and the hole requires draft at 0

#### Scenario: No pull direction
- **WHEN** a draft analysis is asked for without `pull_direction`
- **THEN** the call fails with `error_type` `invalid_input`

### Requirement: Wall thickness per face
`analyze_geometry` with `analysis_type` `thickness` SHALL cast one ray per
face from just inside a point on the face (moved onto the face, not left on a
tessellation chord) along the inward normal, and return each face's
`thickness_mm` (the first hit's distance when the ray leaves through it,
else `null`, listed in `unmeasured`), `min_thickness_mm`,
`max_thickness_mm` and, given `min_thickness_mm`, the `thin_faces`.

#### Scenario: Through the block and out from the hole
- **WHEN** the same block is analyzed for thickness with a 25 mm limit
- **THEN** the top and base read 20 mm, the hole wall reads its material out
  to a drafted wall, every face is measured, and those three are thin

### Requirement: Parts only, within a face limit
The analysis SHALL run on an active part only and analyze at most `limit`
faces (1 to 500), reporting `face_count`, `analyzed` and `truncated`.

#### Scenario: An assembly is active
- **WHEN** `analyze_geometry` runs with an assembly active
- **THEN** it fails with `error_type` `wrong_document_type`
