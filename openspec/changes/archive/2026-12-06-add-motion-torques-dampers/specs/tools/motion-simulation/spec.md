## ADDED Requirements

### Requirement: Torques and dampers in motion studies
The server SHALL register `add_motion_torque` (`component`,
`face_point_mm`, `torque_n_m`, optional `study`) on a cylindrical face and
`add_motion_damper` (`component_a`, `face_point_a_mm`, `component_b`,
`face_point_b_mm`, `damping_n_s_mm`, optional `study`), each read back and
named by the feature it added. A zero torque, a face that is not
cylindrical, the same component at both damper ends and a damping of 0 or
less SHALL be errors. Every adapter layer SHALL expose them.

#### Scenario: A torque spins a disc up
- **WHEN** 0.001 N.m acts on a hinged steel disc (I = 1.9604e-5 kg.m^2)
- **THEN** it turns alpha t^2 / 2 with alpha = 51.01 rad/s^2: 1 461.4 deg
  in 1 s

#### Scenario: A damper settles a spring
- **WHEN** a 5e-4 N.s/mm damper sits beside the 0.01 N/mm spring on the
  0.1872 kg block
- **THEN** the block follows the damped swing (zeta 0.1827) within 0.05 mm
