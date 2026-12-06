# Spec Delta

## ADDED Requirements

### Requirement: Flow projects on assemblies
Every flow tool SHALL accept an active assembly as well as a part. On an
assembly, face items SHALL be `{"component", "point_mm"}`; a bare point
SHALL be an error naming the form.

#### Scenario: A pipe in an assembly
- **WHEN** the 10 mm pipe is inserted into an assembly and its caps carry
  the inlet, the opening and the goals as component faces
- **THEN** the solved drop is the part's (0.70 Pa within 10 %)
