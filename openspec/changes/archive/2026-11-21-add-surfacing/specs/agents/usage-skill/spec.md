# Spec Delta

## ADDED Requirements

### Requirement: The skill covers surfacing

The usage skill SHALL have a surfacing section covering:
- curves: `add_spline` in a 3D sketch, `create_curve_through_points`,
  projected and composite curves, `create_helix`
- building surfaces from sketches, and that sketches for surfaces may be
  open
- picking faces and edges by a point, found with `list_faces`
- knitting, trimming (standard and mutual, keep or remove), extending,
  filling and thickening
- checking a surface with `list_surface_bodies` (area, open edges)
  before thickening or knitting into a solid

#### Scenario: The section exists

- **WHEN** `tests/integration/test_skill_content.py` runs
- **THEN** the skill mentions `create_boundary_surface` and
  `knit_surfaces`
