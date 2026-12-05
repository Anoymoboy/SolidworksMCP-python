# Tasks

Built in phases like `add-configurations-equations`. Each phase follows the
same steps:
1. Probe live.
2. Build the adapter and wire every layer.
3. Write unit tests at 100 % coverage, with no pragmas.
4. Run the live tests.
5. Get the user's approval through live demos.
6. Push, open a PR, wait for CI, merge.

Probes run in process through the adapter, one case per process, on scratch
documents closed without saving. Never switch git branches while a live test
runs. A call that hangs or a modal box: stop and ask the user to read it
out. Before blaming code for a hang, ping SOLIDWORKS with a 30 s limit
(`CLAUDE.md` runbook #14).

The probe part: a 60 x 40 x 10 mm plate with a 10 mm hole through its
centre (an ISO Hole Wizard hole in a second part), saved to a scratch
folder, and a drawing of it with a front view at 1:1.

## 1. Probe the calls (no tools yet)

- [x] 1.1 Probe, `spikes/drawings/probe_drawing_details.py`:
  - `transform`: `ModelToViewTransform`, `Position`, `ScaleDecimal` and
    `GetOutline` of the front view; where the plate's corners and the hole
    centre land on the sheet; the same at 1:2;
  - `section`: `ActivateView`, a sketch line across the view through the
    hole centre (sheet coordinates), `CreateSectionViewAt5` with each
    `Options` value tried, the new view's `Type`, label, outline and
    direction; `flip`;
  - `detail`: a sketch circle around the hole, `CreateDetailViewAt4` with
    `Scale1:Scale2` 2:1, the view's scale and outline;
  - `projected`: `CreateUnfoldedViewAt3` right of and above the front view;
    selected or active parent; `Type` and alignment;
  - `dims`: selecting the left and right edges and the hole edge from model
    points (`SelectByID2` at the sheet point vs `IView.SelectEntity`),
    `AddDimension` / `AddDimension2` for horizontal, vertical, aligned,
    diameter and angle; the `IDisplayDimension` value and text;
    `AutoDimension` (return, schemes); `AddHoleCallout2` on the plain hole
    and on the Hole Wizard hole;
  - `sheet`: `SetupSheet5` to A3 1:2 first angle (paper size codes, the
    format file), `ISheet.GetProperties2` before and after;
  - `title`: the default title block's notes and the property names they
    read; writing the drawing's custom properties and reading the notes'
    text after a rebuild;
  - `inspect`: walking views (`GetFirstView` / `GetNextView`), each view's
    `GetDisplayDimensions` and `GetFirstAnnotation3` chain, annotation
    types; which model dimensions `insert_model_dimensions` brings in.

  Verify: findings in `design.md` (Open Questions) and
  `docs/agents/com-api-pitfalls.md`; the spec amended where a finding
  changes it, before group 2.

## 2. Phase A: views and the view read-back

- [x] 2.1 Pure helpers in `adapters/solidworks/drawing_views.py`: point
  mapping, sides and default positions, label choice, scale parsing, the
  view description, messages. Verify: unit tests at 100 %.
- [x] 2.2 Every layer: `create_section_view`, `create_detail_view`,
  `create_projected_view`, `analyze_drawing_views` (base, wrappers, mock
  with views per drawing). Verify: base, wrapper and mock tests.
- [x] 2.3 Real adapter: the calls, the view count check, removing a sketch
  left behind. Verify: fake-COM unit tests.
- [x] 2.4 Tools: new inputs in `tools/drawing.py`, `create_projected_view`
  registered, `analyze_drawing_views` in `drawing_analysis.py`; support
  levels, hints, classifier rules, tool counts (257 → 258). Verify: tool
  tests.
- [x] 2.5 Live tests (`tests/live/test_live_sw_drawing_views.py`): the
  section (10 x 40 mm outline at 1:1), the detail at 2:1, a projected view right
  of the front, an unknown parent refused. Verify: passing live, then the
  user's sign-off.

## 3. Phase B: dimensions and hole callouts

- [ ] 3.1 Helpers in `adapters/solidworks/drawing_dimensions.py`: kinds,
  points, offsets, the dimension description, messages. Verify: unit tests
  at 100 %.
- [ ] 3.2 Every layer and the real adapter: `add_dimension`,
  `auto_dimension_view`, `add_hole_callout`, `analyze_drawing_dimensions`.
  Verify: base, wrapper, mock and fake-COM tests.
- [ ] 3.3 Tools, support levels, hints, classifier rules, tool counts
  (258 → 259). Verify: tool tests.
- [ ] 3.4 Live tests (`tests/live/test_live_sw_drawing_dimensions.py`):
  60 mm width and 10 mm diameter read back, the hole callout's text, a
  point on nothing refused, auto-dimensioning counted. Verify: passing
  live, then the user's sign-off.

## 4. Phase C: sheet and title block

- [ ] 4.1 Helpers in `adapters/solidworks/drawing_sheet.py`: paper sizes,
  scale and projection, field names, messages. Verify: unit tests at
  100 %.
- [ ] 4.2 Every layer and the real adapter: `update_sheet_format`,
  `update_title_block`, `analyze_drawing_annotations`. Verify: base,
  wrapper, mock and fake-COM tests.
- [ ] 4.3 Tools, support levels, hints, classifier rules. Verify: tool
  tests.
- [ ] 4.4 Live tests (`tests/live/test_live_sw_drawing_sheet.py`): A3 at
  1:2 first angle read back, title fields read back and shown, the
  annotations listed. Verify: passing live, then the user's sign-off.

## 5. Phase D: completeness

- [ ] 5.1 Every layer and the real adapter: `validate_drawing_completeness`
  in `adapters/solidworks/drawing_inspect.py` (the findings from the views,
  dimensions, sheet and properties). Verify: unit tests at 100 %.
- [ ] 5.2 Tool, support level, hint. Verify: tool tests.
- [ ] 5.3 Live test: a drawing missing a section view's dimensions reports
  it; fixed, it is complete. Verify: passing live, then the user's
  sign-off.

## 6. Phase E: docs and close-out

- [ ] 6.1 Docs: the drawing catalog pages, tool counts, API coverage
  (drawing rows), pitfalls, `SKILL.md` and its references (a drawing
  workflow). Verify: `mkdocs build --strict`, the tool-count check and the
  skill tests.
- [ ] 6.2 Commit the probe; archive the change and sync the specs. Verify:
  `openspec/specs/tools/drawing-details/spec.md` exists, and the
  usage-skill spec carries the change.
