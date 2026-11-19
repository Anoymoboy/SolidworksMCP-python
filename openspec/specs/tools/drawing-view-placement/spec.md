# tools/drawing-view-placement Specification

## Purpose
Decides which orientation `create_drawing_view` and `add_drawing_view` give a
new view, so a caller naming the view type (e.g. isometric) gets that view.
## Requirements
### Requirement: A placed view takes its orientation from orientation, else view_type

`create_drawing_view` and `add_drawing_view` SHALL give the new view the
orientation named by `orientation` when it is given, else by `view_type`
when that names an orientation (front, back, left, right, top, bottom,
isometric/iso, trimetric, dimetric, current), else front. The payload's
`orientation` SHALL report the view SOLIDWORKS placed.

#### Scenario: An isometric view from view_type (benchmark Q22)

- **WHEN** a view of E_Q21.SLDPRT is placed with `view_type: "isometric"`
  and no `orientation`
- **THEN** the payload's `orientation` is `*Isometric`

#### Scenario: orientation wins

- **WHEN** `orientation: "top"` and `view_type: "isometric"` are both given
- **THEN** the view is `*Top`

#### Scenario: Neither given

- **WHEN** only `model_path` is given
- **THEN** the view is `*Front`
