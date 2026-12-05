# Proposal

## Why

The server can make a drawing, place model views by orientation, import the
model's dimensions, add notes, center marks, GD&T frames, datum tags and a
BOM. It cannot do the rest of a normal detail drawing, and about fifteen
drawing tools only return `not_supported`:

- **Views that show the inside or a small feature.** `create_section_view`
  and `create_detail_view` are planned only, and there is no projected view
  aligned to its parent. Their planned inputs are sheet coordinates, which
  an agent does not know: it knows the part in model millimetres.
- **Dimensions an agent chooses.** `add_dimension` and `auto_dimension_view`
  are planned only; `insert_model_dimensions` brings in the model's own
  dimensions but cannot dimension a chosen edge, a hole diameter or a
  distance between two features, and there is no hole callout.
- **The sheet itself.** `update_sheet_format` and `update_title_block` are
  planned only: the sheet size, scale, projection angle and the title block
  fields cannot be set.
- **Reading a drawing back.** `analyze_drawing_views`,
  `analyze_drawing_dimensions`, `analyze_drawing_annotations` and
  `validate_drawing_completeness` are planned only, so an agent cannot check
  what a drawing holds (view types and scales, every dimension's value,
  every annotation) or whether it is complete. `list_drawing_views` gives
  names only.

The SOLIDWORKS type library (2025, read 2026-12-05) has the calls:
- `IDrawingDoc.CreateSectionViewAt5(X, Y, Z, SectionLabel, Options,
  ExcludedComponents, SectionDepth)` after a sketch line in the parent view;
  `CreateDetailViewAt4(X, Y, Z, Style, Scale1, Scale2, Label, ShowType,
  FullOutline, JaggedOutline, NoOutline, ShapeIntensity)` after a sketch
  circle; `CreateUnfoldedViewAt3(X, Y, Z, NotAligned)` with the parent
  selected;
- `IView.ModelToViewTransform` (model to sheet), `GetOutline`, `Type`,
  `ScaleDecimal`, `Position`, `GetDisplayDimensions`, `GetFirstAnnotation3`;
- `IModelDocExtension.AddDimension(X, Y, Z, Direction)` (and
  `IModelDoc2.AddDimension2`) after selecting view geometry;
  `IDrawingDoc.AutoDimension(Entities, HScheme, HPlacement, VScheme,
  VPlacement)`; `AddHoleCallout2(X, Y, Z)` with a hole edge selected;
- `IDrawingDoc.SetupSheet5(Name, PaperSize, TemplateIn, Scale1, Scale2,
  FirstAngle, TemplateName, Width, Height, PropertyViewName,
  RemoveModifiedNotes)` and `ISheet.GetProperties2`; the drawing's
  `CustomPropertyManager` for the title block fields.

## What Changes

Eleven planned tools become real and two are new (257 → 259):

- **Views:** `create_section_view` (a cut through a model point, vertical
  or horizontal in the parent view), `create_detail_view` (a circle around a
  model point, at a scale), and the new **`create_projected_view`** (left,
  right, above or below a parent, aligned to it). Each places the view
  beside its parent unless a position is given, and reads back its name,
  type, scale, parent and outline.
- **Dimensions:** `add_dimension` (between model points on edges or
  vertices in a view: linear horizontal, vertical or aligned, a diameter or
  radius, an angle), `auto_dimension_view` (baseline dimensions of one view)
  and the new **`add_hole_callout`** (on a hole's edge). Each reads back the
  dimension's value in mm and its text.
- **The sheet:** `update_sheet_format` (paper size, scale, first or third
  angle projection, an optional sheet format file) and `update_title_block`
  (title, drawing number, drawn, checked and approved by, date, material,
  revision as drawing properties), read back from the sheet and the
  properties.
- **Reading back:** `analyze_drawing_views` (every view's name, type,
  orientation, scale, parent, model and outline), `analyze_drawing_dimensions`
  (every dimension with its view, value, text and whether it is driven),
  `analyze_drawing_annotations` (notes, GD&T, datums, center marks, hole
  callouts, BOM tables, per view and on the sheet) and
  `validate_drawing_completeness` (findings: a view without dimensions, an
  empty title block field, a view off the sheet, a model dimension shown
  nowhere).

Every point an agent gives is in the model's millimetres and is mapped to
the sheet through the view's transform; sheet positions, where given, are
sheet millimetres as in `create_drawing_view`.

Inputs change for the planned tools (none of them ran before); the analysis
tools work on the active drawing, and `drawing_path`, when given, opens it
first.

Not in this change: auxiliary, broken-out, crop and alternate-position
views; balloons; `add_annotation`, `check_drawing_standards`,
`check_drawing_compliance`, `analyze_drawing_comprehensive`,
`generate_drawing_report` and `compare_drawing_versions` (they stay as they
are); multi-sheet management; editing or deleting existing views and
dimensions.

## Capabilities

### New Capabilities
- `tools/drawing-details`: section, detail and projected views; dimensions
  and hole callouts on view geometry; sheet setup and title block; reading a
  drawing back and checking it is complete.

### Modified Capabilities
- `agents/usage-skill`: the drawing workflow adds views, dimensions, the
  title block and the completeness check.

## Impact

- **Touches COM/adapter code.** New adapter methods on the base interface,
  the circuit-breaker and connection-pool wrappers, the mock adapter and new
  mixins (`adapters/solidworks/drawing_views.py`,
  `drawing_dimensions.py`, `drawing_sheet.py`, `drawing_inspect.py`). All
  COM calls stay on the connect thread through `_handle_com_operation`.
- Tools: `drawing.py` and `drawing_analysis.py` inputs and bodies;
  `tool_hints.py`, `support_levels.py`, `error_classifier.py`.
- Docs: the drawing catalog pages, tool counts, API coverage, pitfalls and
  the usage skill.
- Tests: unit tests on the mock and fake COM objects at 100 % coverage, and
  live tests that read every view, dimension and field back.
