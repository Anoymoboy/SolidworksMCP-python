# tools/drawing-details Specification

## Purpose
Lets an agent make a complete detail drawing and check it: section, detail
and projected views; dimensions and hole callouts on chosen geometry; the
sheet's size, scale, projection and title block; and every view, dimension
and annotation read back, with a completeness check. Geometry is given as
model points in mm and mapped to the sheet.

## Requirements
### Requirement: Views are placed from model points and read back
The server SHALL implement `create_section_view` (`view`, `through_mm`,
`direction` `vertical` or `horizontal`, optional `label`, `flip`,
`position_mm`), `create_detail_view` (`view`, `center_mm`, `radius_mm`,
optional `scale`, `label`, `position_mm`) and register
`create_projected_view` (`view`, `side` `left`, `right`, `above` or
`below`, optional `position_mm`). `through_mm`, `center_mm` and
`radius_mm` SHALL be model millimetres; a position left out SHALL place the
view beside its parent, clear of it. Each reply SHALL carry the new view's
`name`, `type`, `orientation`, `scale`, `parent`, `model`, `position_mm`
and `outline_mm`, and the sheet's `views`. An unknown parent view, a point
outside the parent's model, or a call after which the sheet has no new view
SHALL be an error naming the views, with nothing left behind.

#### Scenario: A section through the middle
- **WHEN** a drawing at 1:1 has a front view of a 60 x 40 x 10 mm plate
  with a 10 mm hole through its centre, and `create_section_view` cuts it
  `vertical` through the centre
- **THEN** the reply's `type` is `section`, its `parent` is the front view,
  and its outline less the view margin is 10 mm wide and 40 mm tall within
  0.5 mm (the cut face at 1:1)

#### Scenario: A detail at twice the scale
- **WHEN** `create_detail_view` circles the hole with `radius_mm` 8 and
  `scale` 2
- **THEN** the reply's `type` is `detail`, its scale is `2:1`, and its
  `parent` is the front view

#### Scenario: An unknown parent
- **WHEN** `create_section_view` names a view the sheet does not have
- **THEN** the response has `status: "error"`, lists the sheet's views,
  and the view count is unchanged

### Requirement: Dimensions and hole callouts on view geometry
The server SHALL implement `add_dimension` (`view`, `kind` `horizontal`,
`vertical`, `aligned`, `diameter`, `radius` or `angle`, `points_mm`, optional
`offset_mm`), `auto_dimension_view` (`view`, optional `scheme`) and register
`add_hole_callout` (`view`, `point_mm`). Points SHALL be model millimetres on
the edges or vertices to dimension. Each reply SHALL carry what was selected
and every dimension added with its `value` (mm, or degrees for an angle) and
`text` as SOLIDWORKS reads them back. A point that selects nothing in the
view SHALL be an error naming the point, with nothing added. A dimension
asked for in a detail view SHALL be an error naming its parent view (its
edges cannot be picked).

#### Scenario: The plate's width and the hole's diameter
- **WHEN** `add_dimension` is `horizontal` between points on the plate's
  left and right edges in the front view, then `diameter` on a point of the
  hole's edge
- **THEN** the values read back are 60 and 10 mm

#### Scenario: A hole callout
- **WHEN** `add_hole_callout` points at the edge of a Hole Wizard hole
- **THEN** the reply's text names the hole's diameter

#### Scenario: A point on nothing
- **WHEN** `add_dimension` is given a point 5 mm outside the plate
- **THEN** the response has `status: "error"` naming that point and the
  view's dimension count is unchanged

### Requirement: Sheet setup and title block
The server SHALL implement `update_sheet_format` (`paper_size`, optional
`width_mm` and `height_mm` for `custom`, `scale`, `projection` `first` or
`third`, `format_file`) and `update_title_block` (any of `title`,
`drawing_number`, `drawn_by`, `checked_by`, `approved_by`, `date`,
`revision`, `company`); `title` SHALL be written to the referenced model's
`Description`, which the standard title blocks show, and the reply SHALL
say the model changed. The sheet reply SHALL read the paper
size, its width and height in mm, the scale and the projection back from
the sheet; the title block reply SHALL read every field back from the
drawing's properties and list which sheet notes show it. An unknown paper
size or a field that does not read back as written SHALL be an error.

#### Scenario: An A3 sheet at 1:2, first angle
- **WHEN** `update_sheet_format` sets `A3`, `1:2` and `first`
- **THEN** the reply reads 420 x 297 mm, scale 1:2 and first angle

#### Scenario: Title block fields
- **WHEN** `update_title_block` sets `title` "Plate" and `drawn_by` "MS" on
  an A3 sheet with the standard format
- **THEN** both read back as written, and the title block's notes show
  "Plate" and "MS"

### Requirement: A drawing is read back and checked for completeness
The server SHALL implement `analyze_drawing_views`,
`analyze_drawing_dimensions`, `analyze_drawing_annotations` and
`validate_drawing_completeness` on the active drawing (`drawing_path`, when
given, opens it first). They SHALL be read-only. The views analysis SHALL
describe every view as the view tools do; the dimensions analysis SHALL
give every dimension's `view`, `name`, `value`, `text`, `kind` and `driven`;
the annotations analysis SHALL give notes, GD&T frames, datum tags, center
marks, hole callouts and tables per view and on the sheet. The completeness
check SHALL return `complete` and `findings`, each with a `code`
(`no_views`, `view_without_dimensions`, `empty_title_field`,
`view_off_sheet`, `model_dimension_not_shown`), a `message` naming the tool
that fixes it, and the `view` when there is one.

#### Scenario: A drawing missing dimensions
- **WHEN** a drawing has a front and a section view, and only the front view
  has dimensions
- **THEN** `validate_drawing_completeness` reports `complete: false` with a
  `view_without_dimensions` finding for the section view

#### Scenario: A complete drawing
- **WHEN** every view has dimensions, every title field is filled and every
  view lies on the sheet
- **THEN** `complete` is true and `findings` is empty

### Requirement: Every adapter layer exposes the drawing details
The base adapter interface, circuit breaker, connection pool, mock adapter
and real adapter SHALL each expose `create_section_view`,
`create_detail_view`, `create_projected_view`, `add_dimension`,
`auto_dimension_view`, `add_hole_callout`, `update_sheet_format`,
`update_title_block`, `analyze_drawing_views`,
`analyze_drawing_dimensions`, `analyze_drawing_annotations` and
`validate_drawing_completeness`. The mock SHALL keep sheets, views,
dimensions, annotations and properties per drawing with the same names,
errors and findings, so tests run without SOLIDWORKS.

#### Scenario: Mock completeness
- **WHEN** the mock places a front view, adds a section view and one
  dimension on the front view
- **THEN** `validate_drawing_completeness` reports the section view without
  dimensions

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

### Requirement: Weld symbols, datum targets and layers
The server SHALL register `add_weld_symbol` (`view`, `edge_point_mm`,
`symbol`, `size`, `length`, `side` arrow, other or both, `field_weld`,
`all_around`), `add_datum_target` (`view`, `point_mm`, `label`),
`add_drawing_layer` (`name`, `description`, `color`, `visible`, `current`)
and `list_drawing_layers`. Each SHALL read back what it set: the weld
texts per side and both flags, the view's datum target count, and the
layer's colour, visibility and whether it is current. A point on no edge,
an unknown symbol or side, a malformed target label and a layer name in
use SHALL be errors. Every adapter layer SHALL expose them.

#### Scenario: A fillet weld on both sides
- **WHEN** a 5 x 50 fillet weld goes on both sides of a plate edge with
  the field-weld flag and all around
- **THEN** both sides read "5", fillet, "50" and both flags read set

#### Scenario: A hidden current layer
- **WHEN** a red layer "Welds" is added hidden and current
- **THEN** it reads [255, 0, 0], hidden and current; adding "Welds" again
  is refused
