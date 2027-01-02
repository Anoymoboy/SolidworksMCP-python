# Drawings

A detail drawing step by step, every result read back. Points are model
points in mm (the frame `list_faces`, `list_edges` and `measure_entities`
report); the tools map them onto the sheet through each view. Sheet positions
(`position_mm`) are sheet mm and optional: a view left without one goes beside
its parent, clear of the views already there.

## The order

1. Save the part, `create_drawing`, and `create_drawing_view` for the main
   view (front, top, ...).
2. `update_sheet_format`: the paper (A4-A0, A-E, or `custom` with
   `width_mm` and `height_mm`), the `scale` and the `projection` angle. Set it
   **after** placing the first view: a new drawing is 2:1 and its views take
   the sheet's scale. A view placed with its own `scale` ("1:2" or 0.5) keeps
   it when the sheet's changes; `set_view_scale` with "sheet" puts it back. A
   standard size loads a standard format with a title block; a custom size
   has none.
3. More views:
   - `create_projected_view` with `side` (`right`, `left`, `above`,
     `below`), aligned with its parent;
   - `create_section_view` through a model point, `direction` `vertical`
     (the view goes right) or `horizontal` (below), e.g. through a hole's
     centre;
   - `create_detail_view` around a model point with `radius_mm` on the model
     and `scale` (twice the parent's by default);
   - `create_auxiliary_view` with a model point on a slanted straight edge
     (a chamfer): the view looks square onto it, turned on the sheet, so its
     outline is the box round the turned view. Not from a detail view;
   - `create_break_view` between two model points to shorten a long part
     (it reports how much the view shortened), `crop_view` to a circle
     around a model point, `add_centerlines` for shafts and holes seen
     side-on.
   Weld symbols (`add_weld_symbol`: type, size, length, arrow or other
   side), datum targets (`add_datum_target`, e.g. A1) and layers
   (`add_drawing_layer`, `list_drawing_layers`) go on view edges or the
   drawing. `add_general_table` writes a table of given cells;
   `rename_sheet` and `reorder_sheets` tidy the sheets.
   `analyze_drawing_views` lists every view's name, type, scale and parent.
4. Dimensions: `insert_model_dimensions` (it may fall back to
   auto-dimensions), `auto_dimension_view` for one view, then
   `add_dimension` for what is missing: `horizontal`, `vertical` or
   `aligned` between two points on edges, `diameter` or `radius` with one
   point on the circle or arc, `angle` with one point on each edge.
   Filter model dimensions with `features` (owning sketches or features)
   or `marked_only` (true for marked dimensions only). Filters disable
   automatic fallback. For a distance, set `arc_condition` to center, min
   or max, once for all arcs or in a pair in endpoint order.
   `add_hole_callout` with a point on a hole's edge. Each value is read back;
   `analyze_drawing_dimensions` lists them all.
5. Tidy the sheet: `move_drawing_view` (projections follow their
   parent), `align_drawing_view`, `set_view_scale` for one enlarged view.
   `add_surface_finish` on a machined surface's edge (Ra, machining,
   method), `auto_center_marks`, `add_note`, `add_gtol`, `add_datum_tag`, and
   `insert_bom_table` and `add_balloons` (item numbers, no BOM needed;
   a second call on the same view adds none and errors) for an assembly;
   `analyze_drawing_annotations` lists them.
6. `update_title_block`: `title` (written to the part's Description, which
   the standard title blocks show; the part then needs saving),
   `drawn_by`, `date`, `checked_by`, `approved_by`, `revision`, `company`,
   `drawing_number`. The reply's `not_shown` lists fields this format shows
   nowhere (the standard formats show the file name as the drawing number).
7. `validate_drawing_completeness`. Fix each finding with the tool its
   message names and run it again until `complete` is true (values count as
   shown only in the same units: 30 degrees is not 30 mm):

| Finding | Fix |
| --- | --- |
| `no_views` | `create_drawing_view` |
| `view_without_dimensions` | `add_dimension`, `auto_dimension_view` |
| `view_off_sheet` | `position_mm`, or a smaller scale or bigger paper |
| `empty_title_field` | `update_title_block` |
| `model_dimension_not_shown` | `add_dimension` where a view shows it, or `create_projected_view` |

8. More sheets: `add_sheet` (name, paper size, scale) makes a new sheet
   current, and new views go on it; `activate_sheet` switches back;
   `list_sheets` shows each sheet's views; `delete_sheet` removes one with
   its views. Set each sheet's scale with `update_sheet_format` after its
   views, as on the first.
9. Revisions: `add_revision` with a `description` (the label and date
   default to the next one and today) keeps the revision table;
   `list_revisions` reads it back. Write the same revision into the title
   block with `update_title_block` (`revision`).
10. Fixes: `analyze_drawing_annotations` names each annotation;
    `edit_drawing_annotation` changes a note's `text`, a dimension's
    `prefix`/`suffix`/callouts, or moves one annotation with `x_mm` and `y_mm`
    from the lower left of the sheet; `delete_drawing_annotation` removes one. A dimension's value
    follows the model (`set_dimension`). `set_drawing_view_exploded` shows an
    assembly view exploded (the assembly needs an exploded view, saved).
11. `save_file` with a `.slddrw` path, `export_pdf`; `print_document` sends
    it to a printer (an output file for Microsoft Print to PDF).

## Picking points

- A point must lie on an edge the view shows, within 0.5 mm. A hole's edge:
  its centre plus its radius along x, at the face the view looks at.
- In a side view, pick the thickness with the two edges that run through it,
  e.g. `[[60, 20, 0], [60, 20, 10]]` for a 10 mm plate seen from the right.
- Dimensions can't go in a detail view: dimension the feature in its parent.

## Checks

- A section view's `outline_mm` less its margin is the cut face at the
  view's scale; the margin is not fixed (about 4.3 mm a side at 1:1, more at
  1:2), so don't measure sizes off outlines.
- Compare each dimension's `value` with the model (`list_model_dimensions`,
  `measure_entities`): a dimension reads the model, so a wrong number means
  the wrong edge was picked.
