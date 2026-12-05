# Design

## Context

Drawing code today:
- `io.py`: `create_drawing`, `_place_view` (`CreateDrawViewFromModelView3`,
  sheet position in mm, confirmed by the view count), `list_drawing_views`
  (names), `add_note`, `auto_center_marks`.
- `documentation.py`: `insert_model_dimensions` (`InsertModelAnnotations3`)
  and `arrange_dimensions`.
- `drawing_standard.py`: `insert_bom_table`, `set_sheet_scale`, `add_gtol`,
  `add_datum_tag`, `generate_drawing_package`.
- `tools/drawing.py` and `tools/drawing_analysis.py` register the planned
  tools with inputs no adapter reads (sheet coordinates, `drawing_path`
  required).

The type library gives the calls in the proposal. What it does not say, and
the probe must settle:
- whether `IView.ModelToViewTransform` maps a model point (metres) to the
  sheet (metres) including the view's scale and position, or only to the
  view's own space (then `IView.Position` and `ScaleDecimal` finish it);
- how to sketch the section line and detail circle in the parent view
  (`ActivateView` then `SketchManager.CreateLine` / `CreateCircle` in sheet
  coordinates?), whether the line must extend past the outline, and which
  side the section looks from (the arrows' direction);
- `CreateSectionViewAt5`'s `Options` (`swCreateSectionViewAtOptions_e`) and
  what it returns under late binding; the new view's `Type`
  (`swDrawingViewTypes_e`);
- `CreateDetailViewAt4`'s scale arguments (`Scale1:Scale2`) and the circle
  radius it uses;
- `CreateUnfoldedViewAt3`: which side a position gives, and whether the
  parent must be selected or only active;
- selecting view geometry by a sheet point (`SelectByID2("", "EDGE", x, y,
  0, ...)` on the sheet, or `IView.SelectEntity` on an entity from
  `GetVisibleEntities2`); which `AddDimension` variant places a horizontal,
  vertical or aligned dimension, a diameter and an angle; reading the new
  `IDisplayDimension`'s value and text;
- `AutoDimension`'s return and schemes; `AddHoleCallout2` on a Hole Wizard
  hole and on a plain cut;
- `SetupSheet5`'s paper size codes and whether a sheet format file is
  needed for a standard size; `ISheet.GetProperties2`'s array;
- which drawing properties the default title block shows (and whether they
  come from the drawing or the model).

## Goals / Non-Goals

**Goals:**
- Section, detail and projected views from model points, each read back.
- Dimensions and hole callouts on chosen view geometry, each value read
  back in mm.
- Sheet size, scale, projection and title block fields set and read back.
- Every view, dimension and annotation of a drawing readable, and a
  completeness check an agent can act on.

**Non-Goals:**
- Auxiliary, broken-out, crop and alternate-position views; balloons;
  multi-sheet management; editing or deleting views and dimensions; the
  other planned analysis tools named in the proposal.

## Decisions

### D1. Model points in, sheet points out of sight

Every geometry input is a point in the model's coordinates in mm (the same
frame `list_faces`, `list_edges` and `measure_entities` report). The adapter
maps it to the sheet with the view's transform (D1 is settled by the probe:
`ModelToViewTransform` alone or with `Position` and `ScaleDecimal`). Sheet
positions for new views are optional sheet mm, as in `create_drawing_view`;
left out, a view goes beside its parent on the side the projection implies:
beside the parent's model box mapped onto the sheet (`GetPartBox`, the box of
an assembly), not its outline, which grows once a section line is drawn in
it. The gap is the spacing plus half the model's largest size at the view's
scale, and the view steps past any view already in its way.

### D2. Modules

Four mixins, each with pure helpers first then the COM side:
`drawing_views.py` (section, detail, projected; the view description used
everywhere), `drawing_dimensions.py` (dimension, auto-dimension, hole
callout), `drawing_sheet.py` (sheet setup, title block) and
`drawing_inspect.py` (the three analyses and the completeness check). Tools
stay in `tools/drawing.py` and `tools/drawing_analysis.py`; the planned
inputs are replaced (nothing ran on them).

### D3. A view read back

Every view tool replies with the new view's `name`, `type` (`section`,
`detail`, `projected`, `model`, ...), `orientation`, `scale` (e.g. `2:1`
and the decimal), `parent`, `model`, `position_mm` and `outline_mm` (sheet
box), and `views` (the sheet's view names). A view call is an error unless
the sheet's view count grows by one; an empty sketch line or circle left in
the parent is deleted.

### D4. Section and detail

`create_section_view`: `view` (parent), `through_mm` (a model point),
`direction` (`vertical` or `horizontal` in the parent), `label` (default
the next free letter), `flip` (look from the other side), `position_mm`.
The line is sketched across the parent's outline with a margin.
`create_detail_view`: `view`, `center_mm` (model), `radius_mm` (model),
`scale` (detail scale as a number or "2:1", default twice the parent's),
`label`, `position_mm`.
`create_projected_view`: `view`, `side` (`left`, `right`, `above`,
`below`), `position_mm`.

### D5. Dimensions

`add_dimension`: `view`, `kind` (`horizontal`, `vertical`, `aligned`,
`diameter`, `radius`, `angle`), `points_mm` (one model point on a circular
edge for a diameter or radius, two on edges or vertices otherwise),
`offset_mm` (how far the text sits from the geometry on the sheet, default
10). The entities are picked through the view by the model point (the
view's visible edge nearest it, within 0.5 mm, selected with
`IView.SelectEntity`), the dimension added,
and its value read back in mm (an angle in degrees) with its text; a
selection that finds nothing is an error naming the point. A reply value
that is not what the geometry gives is reported as it is: the dimension
reads the model. `auto_dimension_view`: `view`, `scheme` (`baseline`,
`chain`, `ordinate`), and the count and values of the dimensions it added.
`add_hole_callout`: `view`, `point_mm` on the hole's edge; the callout's
text read back.

### D6. Sheet and title block

`update_sheet_format`: `paper_size` (`A4`...`A0`, `A`...`E`, or `custom`
with `width_mm` and `height_mm`), `scale` (number or "1:2"),
`projection` (`first` or `third`), `format_file` (optional `.slddrt`); read
back from `ISheet.GetProperties2`. `update_title_block`: any of `title`,
`drawing_number`, `drawn_by`, `checked_by`, `approved_by`, `date`,
`revision`, `company`, written as the drawing's custom
properties under the names the default title block reads (settled by the
probe); the reply reads every property back and lists the title block notes
that show each.

### D7. Inspection and completeness

`analyze_drawing_views`: every view as in D3. `analyze_drawing_dimensions`:
every display dimension with `view`, `name`, `value` (mm or degrees),
`text`, `driven` and `kind`; counts per view. `analyze_drawing_annotations`:
notes (text), GD&T frames, datum tags, center marks, hole callouts and
tables, per view and on the sheet. `validate_drawing_completeness`: a list
of `findings` (`code`, `message`, `view`), each one an agent can fix with a
named tool: `view_without_dimensions`, `empty_title_field`,
`view_off_sheet`, `model_dimension_not_shown` (a dimension of the model in
no view), `no_views`; `complete` is true when there are none.

### D8. The mock

The mock keeps per-drawing sheets (size, scale, projection, properties),
views (type, parent, scale, position, outline from a canned block), and
dimensions and annotations per view, with the same names, errors and
findings, so tests check the shapes without SOLIDWORKS.

## Risks / Trade-offs

- **Selection on the sheet.** A model point maps to a sheet point; an edge
  hidden in that view, or two edges at the same place, selects the wrong or
  no entity. The tools select through the view and report what they hit
  (its type and length or radius) so the agent can check it.
- **Title blocks differ.** A custom sheet format may read other property
  names; the reply lists which notes show each field, so an empty one is
  visible rather than silent.
- **Scope.** Thirteen tools; the change is built in phases (views,
  dimensions, sheet, inspection) and each merges on its own.

## Migration Plan

The planned tools returned `not_supported`; their new inputs replace inputs
nothing read. Existing drawing tools are unchanged. Rollback is reverting the
change.

## Probe Findings (task 1.1, 2026-12-05)

Settled live on SOLIDWORKS 2025 with the 60 x 40 x 10 mm plate (pitfall
#60):
1. **D1 stands:** `ModelToViewTransform.ArrayData` maps a model point to the
   sheet as `t + scale * (p . R)` in metres, for model and projected views,
   computed in Python (`MathUtility` fails under late binding). A detail
   view's transform has its own origin, so points in a detail view are
   mapped through its parent and the detail's offset (phase B).
2. **Sheet first:** the default template gives a 2:1 sheet with no format,
   and `create_drawing_view`'s `scale` is ignored; the live tests set the
   sheet scale first. View outlines carry a 4.3 mm margin per side.
3. **Section, detail, projected (D4):** the section line is sketched in
   sheet metres in the active parent, past its outline;
   `CreateSectionViewAt5(..., 0, None, 0)` makes type 2. The detail circle's
   radius is the model radius times the parent's scale; type 3, and its
   outline is not the circle's size, so a detail is checked by its scale and
   label. A projected view needs the parent active and selected (null
   callout) before each call; type 4, aligned, on the side of the point.
4. **Dimensions (D5):** edges are selected at the mapped point nudged 0.5 mm
   into the part; `AddDimension2` gives a distance (type 2) or a diameter
   (type 6); `Extension.AddDimension` returned None and is not used. A
   point off the part selects nothing. `AutoDimension(1, scheme, 1, scheme,
   1)` adds baseline dimensions. `AddHoleCallout2` works on plain and Hole
   Wizard holes; its text is the prefix, value and suffix.
5. **Sheet (D6):** `SetupSheet5` with the format code equal to the paper
   code (A4 6, A3 8, ...) loads the standard format; `GetProperties2()`
   reads size, format, scale, projection and the size in metres. Custom
   sizes need a format file (phase C settles the form).
6. **Title block (D6 amended):** the standard formats show the drawing's
   `DrawnBy`, `DrawnDate`, `CheckedBy`, `CheckedDate`,
   `EngineeringApproval`, `EngAppDate`, `CompanyName` and `Revision`, and the
   model's `Description` (the title), `Material` and `Finish`; the drawing
   number field shows the file name. So `title` is written to the model's
   `Description` (the reply says the part changed), `material` stays
   `set_material`'s, `drawing_number` is written as a drawing property and
   reported as shown nowhere unless the format reads it, and `approved_by`
   is `EngineeringApproval`.
7. **Inspection (D7):** views walk from `GetFirstView` (the sheet) by
   `GetNextView`; `GetDisplayDimensions` and the annotation chain read every
   dimension (value through `GetDimension2(0).Value`) and annotation type.
8. **Phase B (2026-12-05):** picking edges by the model point through
   `GetVisibleEntities2` / `GetClosestPointOn` / `SelectEntity` is exact and
   needs no sheet coordinates, so it replaced `SelectByID2`. A detail view
   lists no visible entities and `SelectByID2` finds nothing in it, so a
   dimension asked for in a detail view is refused, naming the parent view.
9. **Phase C (2026-12-05):** a custom paper (12) with format 13 (none)
   takes `width_m` and `height_m`; format 12 with a `.slddrt` loads the file,
   whose own size wins. `IAnnotation.OwnerType` is 2 for the sheet format's
   own items, so `analyze_drawing_annotations` counts them apart. Writing the
   referenced part's `Description` shows in the title box. A view's outline
   margin is not fixed (about 5.9 mm a side at 1:2), so views are sized from
   the model box, never the outline.
10. **Phase D (2026-12-05):** `insert_model_dimensions` falls back to
    auto-dimensions on SW 2025, which carry their own names, so a model
    dimension counts as shown when a drawing dimension has its name or its
    value (0.01). Pictorial and detail views are not asked for dimensions; a
    view's position on the sheet is judged by its model box, not its outline.
