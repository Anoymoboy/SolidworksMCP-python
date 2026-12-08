# tools/ray-casting Specification

## Purpose
Rays cast at a part's solid bodies, hits read back.

## Requirements

### Requirement: Rays are cast at the active part and their hits read back
The server SHALL register `cast_rays` (`rays`: 1 to 100 of `origin_mm`, three
numbers, and `direction`, three numbers not all zero). For each ray the reply
SHALL list its hits nearest first, each with `point_mm`, `distance_mm` along
the ray, `entering` (true where the ray goes into material), the face's
outward `normal` and `face_area_mm2`, and SHALL give the ray's
`material_mm` (length inside material) and `starts_inside`. A ray that hits
nothing SHALL have no hits. Bad rays, a part with no solid body and any
document but a part SHALL be refused.

#### Scenario: Down through a block
- **WHEN** a ray from (20, 15, 100) mm along (0, 0, -1) is cast at a 40 x 30
  x 20 mm block
- **THEN** it hits z 20 entering at 80 mm with normal (0, 0, 1) and z 0
  leaving at 100 mm with normal (0, 0, -1), and `material_mm` is 20

#### Scenario: From inside
- **WHEN** a ray starts inside the block
- **THEN** `starts_inside` is true and its first hit is leaving

### Requirement: Every adapter layer exposes cast_rays
The base adapter interface, circuit breaker, connection pool, mock adapter
and real adapter SHALL each expose `cast_rays`, the mock with the same names
and errors.

#### Scenario: Mock rays
- **WHEN** the mock casts a ray down through its canned part
- **THEN** it reports an entering and a leaving hit
