# tools/model-dimensions Specification

## Purpose
Lets an agent list the dimensions of the active part by full name, so a named dimension can be read and changed with `set_dimension`.

## Requirements
### Requirement: Every model dimension is listed once

`list_model_dimensions` SHALL list the display dimensions of every feature
and sketch in the active part, each with `full_name`, `feature`, `value`,
`system_value` and `type` (`length`, `angle` or `count`), so a named sketch
dimension can be found and passed to `set_dimension`. A dimension that several features show (a revolve shows
its sketch's dimensions) SHALL be listed once, under the first feature that
shows it.

#### Scenario: A named sketch dimension

- **WHEN** Part-H1001 is open and `list_model_dimensions` runs
- **THEN** the list includes `B@Sketch1` with value 55, the other 13
  dimensions of Sketch1 once each under `Sketch1`, and none of them again
  under `Revolve1`
