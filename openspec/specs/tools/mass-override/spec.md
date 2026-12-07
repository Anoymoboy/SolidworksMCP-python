# tools/mass-override Specification

## Purpose
Lets an agent make a simplified model report its real mass and centre of
mass.

## Requirements
### Requirement: Mass and centre of mass can be overridden
The server SHALL register `override_mass_properties` (`mass_kg`,
`center_of_mass_mm`, or `clear`) for the active part or assembly. It SHALL
set the override on the active configuration, read the mass properties
back and reply with them before and after; a value that does not read back
SHALL be an error. `clear` SHALL remove both overrides and SHALL NOT be
given with values; nothing asked, a mass of 0 or less, a centre that is not
three numbers, and a drawing SHALL be errors.

#### Scenario: A steel block
- **WHEN** a 24 000 mm3 Plain Carbon Steel block is given 1.25 kg and then a
  centre of mass at (10, 20, 30) mm
- **THEN** it reads 1.25 kg at (10, 20, 30) mm with its volume unchanged,
  and after `clear` 187.2 g at (20, 15, 10) mm again

### Requirement: Every adapter layer exposes override_mass_properties
The base adapter interface, circuit breaker, connection pool, mock adapter
and real adapter SHALL each expose `override_mass_properties`, the mock
with the same validation, and the real adapter SHALL include every exported
mixin among its bases.

#### Scenario: Mock override
- **WHEN** the mock overrides the mass and then clears it
- **THEN** it reads the given mass and then the canned 24 g block again
