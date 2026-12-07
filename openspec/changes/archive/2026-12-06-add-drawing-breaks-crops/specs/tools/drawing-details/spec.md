## ADDED Requirements

### Requirement: Break views, cropped views and centerlines
The server SHALL register `create_break_view` (`view`, `from_mm`, `to_mm`,
`direction` vertical or horizontal, `style`), `crop_view` (`view`,
`center_mm`, `radius_mm`) and `add_centerlines` (`view`). A break SHALL be
read back as broken with the model length removed and how much the view
shortened; a crop as cropped; centerlines by the count added. Two break
points at the same place across the view, a second crop of a view and a
view that gets no centerline SHALL be errors. Every adapter layer SHALL
expose them, the mock with the same errors.

#### Scenario: A long bar broken at 1:2
- **WHEN** model x 50 to 150 mm of a 200 mm bar is broken out of a 1:2 view
- **THEN** 100 mm of model is removed and the view is 40 mm shorter (50 mm
  of sheet less the 10 mm gap)

#### Scenario: A shaft gets its centerline
- **WHEN** centerlines are added to a view of a shaft seen side-on
- **THEN** one is added; a bar seen face-on is refused
