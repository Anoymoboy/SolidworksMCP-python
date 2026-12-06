# Spec Delta

## ADDED Requirements

### Requirement: Openings are closed with lids
The server SHALL register `add_flow_lids` (`face_points_mm`, optional
`thickness_mm`, 3 by default). For each point on a flat face around an
opening it SHALL add a lid covering the face, grown outward by the
thickness, and return the volume added. A curved face, a face with no
opening, a lid that makes a second body or does not grow the part outward,
and a document that is not a part SHALL be errors.

#### Scenario: An open tube made ready for internal flow
- **WHEN** both ring-shaped ends of a 10 mm bore tube get 3 mm lids and the
  tube is solved with water at 0.01 m/s through them
- **THEN** each lid adds pi 15^2 3 mm^3 and the drop is the capped pipe's
  (0.70 Pa within 10 %)
