# Design

## Approach: probe first, then build

Every topic starts with a spike in `spikes/sheet_metal/` that builds the
feature once on SOLIDWORKS 2025 and records what worked in
`docs/agents/com-api-pitfalls.md` (selection marks, enum values, by-reference
arguments, the feature's `*FeatureData` interface). Q1 and Q6 showed that a
call can "succeed" with wrong geometry, so a probe passes only when it checks a
number (volume, flat length, bend count), not just a returned feature.

## API entry points (from the 2025 type library)

| Topic | Create | Edit / read back |
|---|---|---|
| Bend calculation | `IBaseFlangeFeatureData`, `InsertSheetMetalBaseFlange2` | `ISheetMetalFeatureData.GetCustomBendAllowance` → `ICustomBendAllowance` (`Type`, `KFactor`, `BendAllowance`, `BendDeduction`, `BendTableFile`) |
| Gauge table | `IBaseFlangeFeatureData.UseGaugeTable`, `GaugeTablePath` | `ISheetMetalGaugeTableParameters` (`GetAvailableGaugeNumbers`, `GetCurrentGaugeNumber`) |
| Closed corner | `IModelDoc2.InsertSheetMetalClosedCorner` | `IClosedCornerFeatureData` |
| Jog | `IModelDoc2.InsertSheetMetalJog` | `IJogFeatureData` |
| Sketched bend | `IFeatureManager.InsertSheetMetal3dBend` | `ISketchedBendFeatureData` |
| Unfold / Fold | `IModelDoc2.InsertSheetMetalUnfold` / `InsertSheetMetalFold` | `IUnfoldFeatureData` / `IFoldFeatureData` |
| Convert | `IFeatureManager.InsertConvertToSheetMetal2` | `IConvertToSheetMetalFeatureData` |
| Forming tool | `IFeatureManager.InsertFormToolFeature` | `ILibraryFormToolFeatureData` (`SetPlacementFace`, `RotationAngle`) |
| Curved edge flange | `InsertSheetMetalEdgeFlange2` (existing) | `IEdgeFlangeFeatureData` |
| Hem width | `InsertSheetMetalHem2` (existing) | `IHemFeatureData` |
| Flange profile / offsets | `InsertSheetMetalEdgeFlange2` (existing) | profile sketch (first sub-feature): `ISketchRelationManager.DeleteRelation`, `ISketchPoint.SetCoords` under `SetAddToDB`; `IEdgeFlangeFeatureData` relief (`UseDefaultBendRelief`, `UseReliefRatio`, `ReliefWidth`) |
| Per-flange bend radius | — | `IEdgeFlangeFeatureData.UseDefaultBendRadius`, `BendRadius`, `UseDefaultBendAllowance` + custom allowance |
| Gauge table on an existing part | — | `IBaseFlangeFeatureData` (`UseGaugeTable`, `GaugeTablePath`, `ThicknessTableName`, `TableRadius`, `GetTableThicknesses`, `GetTableRadii`) |
| Flat pattern check | `set_sheet_metal_flat` (existing) | flat body box per axis; face outline overlap from the flat body's faces |

## Settled by the benchmark run (2026-11-11)

`benchmark-findings.md` records what the sheet metal benchmark proved on SW 2025; the
scripts are in `spikes/sheet_metal/benchmark/`. In short:

- **Closed corner** selects the flange *end faces* (`IEntity.Select4`, the
  faces that get extended), then `InsertSheetMetalClosedCorner()` and the
  type/gap/ratio/open-bend edit through `IClosedCornerFeatureData`. It builds
  only between separate flange features.
- **Convert to sheet metal**: fixed face mark 0, bend edges mark 1, no rip
  edges; the call returns False even when it builds. Rip corners default to
  open butt (the benchmark's areas matched only with it).
- **Forming tool**: face selected at the tool's centre point, then
  `InsertFormToolFeature(path, flip, rot, "", False, True, True, True, False)`.
- **Gauge tables** read `.xls` through Excel; without a working Excel the
  gauges list but their values do not, K becomes −1 and the body vanishes.
  Tools that apply a gauge table check for that and fall back to reading the
  table themselves.
- **`AccessSelections` must always be released** (`finally:
  ReleaseSelectionAccess()`): an exception between the two leaves the part
  rolled back with no body.

## Decisions

- **Settings on existing tools, new tools for new features.** Bend calculation
  and gauge tables are options of the Sheet-Metal feature, so they extend
  `create_base_flange` and get one editing tool; each new feature type gets its
  own tool, matching `add_edge_flange` / `add_hem` / `add_miter_flange`.
- **Geometry by points in mm**, as today: faces, edges and bends are named by a
  point on them; lines for jog and sketched bend are two points on the face.
  The adapter makes the sketch, so callers never manage sketch state.
- **Feature-data edits through `ModifyDefinition`** for anything the insert
  call doesn't take (as `add_edge_flange` does for gap and trim side bends).
- **Clean up on failure.** Any sketch or plane a tool made is deleted when the
  feature builds nothing, so "fail without changing the part" keeps holding.
- **Module size.** New builders go in `sheet_metal_features.py`; shared helpers
  (point → entity, `_sm_latest`, clean-up) stay in `sheet_metal.py`.

## Risks and stop rules

- **Convert to Sheet Metal** returned False before; the benchmark found the route
  that builds (above). Because the return value lies, the tool checks the
  feature tree and body instead.
- **Hem width.** Six routes failed, the sixth in the benchmark: editing the hem's
  profile sketch (the line is held on the edge by one relation; moving it
  fails, deleting the relation breaks the rebuild). Remaining:
  `IHemFeatureData` offsets through `ModifyDefinition` on a rebuilt part. Stop
  rule: that route; then the fallback route (full-width hem, then a through
  cut of the inset ends, folded state) is used and must reproduce Q6's
  138.13 g.
- **Jog.** `InsertSheetMetalJog` built nothing in ~150 argument and selection
  combinations. The user chose (2026-11-12) to build `add_jog` as two sketched
  bends: the far one first, flipped, then the near one at the same position,
  the lines `m + BA` apart (pitfall #40). The tree shows two Sketched Bend
  features, not a Jog; the geometry and mass are the same.
- **Closed corner volume.** A butt corner trims the neighbouring flange as
  well, so the part can lose volume; the corner tests check face positions
  instead of volume (pitfall #39).
- **Flange profile edits** rewrite the profile sketch's points; the benchmark did it
  by deleting the sketch's relations first. The tool keeps the relation that
  holds the profile on its edge where it can, and restores the flange if the
  rebuild fails.
- **Forming tools** need a forming tool part. The Design Library path is read
  from the SOLIDWORKS install (`ntpath`, as the simulation material library
  does) and is never written to; any `.SLDFTP` path also works.
- **Forming tool patterns**: a linear pattern feature of a form tool feature is
  not proved yet; repeated placement is (D2001), so it is the fallback.
- **Curved edges** may need a different profile route; if
  `InsertSheetMetalEdgeFlange2` refuses an arc, the error names it and the
  existing rejection stays.

## Testing

- Fake-COM unit tests for every adapter path (success, each failure,
  clean-up), mock adapter, pass-through tests for base, breaker and pool, tool
  tests on the mock; 100 % coverage of new code, no pragmas.
- One live test per requirement scenario in `tests/live/test_live_sw_sheet_metal.py`
  (split into a second file if it grows past the layout rules), each checking
  the number in the scenario.
- Benchmark questions from the user become extra live regression tests, as Q1–Q6
  did.

## Phase 3: Unfold / Fold, and curved edges (2026-11-13)

Evidence: `spikes/sheet_metal/probe_unfold_fold.py`, `probe_fold_marks.py`,
`probe_curved_flange.py`, `check_curved_flange.py`, `smoke_phase3.py`;
pitfall #46.

- **Unfold / Fold.** Both read the fixed face under mark 1 and the bends
  under mark 0. The bends are selected as bend features: after an unfold,
  their faces are flat. `add_unfold` names bends by a point on each bend's
  curved face (`IFace2.GetFeature`), or takes every bend. `add_fold` refolds
  the newest Unfold's bends (`IFoldsFeatureData.Bends`), or the named ones.
  On the L channel the flat length is 146.712 mm (96 + BA 4.712 + 46). A
  1000 mm³ slot cut while flat folds with the part.
- **Curved edges.** No route builds a flange along a curved edge through the
  API. Tried: Edge Flange with 12 profile variants, a miter flange on the arc
  and over the tangent chain (which builds only on the straight edges), and a
  Swept Flange with three path forms. As the design allowed, the rejection
  stays and now gives the reason; the requirement changed to match.

## Phase 4: Convert to Sheet Metal (2026-11-13)

Evidence: `spikes/sheet_metal/probe_convert.py`; pitfall #47.

- The benchmark's route builds first time on a shelled box: fixed face on mark 0,
  bend edges on mark 1, no rips. The tool judges success by a new
  `SolidToSheetMetal` feature and a body, and removes anything new if not.
- **Thickness is required.** The API takes a thickness and has no "use the
  body's thickness" option, so `thickness_mm` is required (the spec's "or the
  body's own thickness" was dropped).
- **Corner types** probed: 0 open butt, 1 overlap, 2 underlap. Relief stays
  rectangular at ratio 0.5, the SOLIDWORKS default.
- **The live check is the flat extents, not the area.** The extents are an
  exact hand calculation (175.068 × 135.068 mm). The area depends on how the
  rips and reliefs trim each corner, so the scenario now checks the extents to
  0.01 mm and reports the area as evidence.

## Phase 5: Forming tools (2026-11-13)

Evidence: `spikes/sheet_metal/probe_forming.py`; pitfall #48.

- **Placement.** The benchmark's call works; the tool is centred where the face
  is picked, so the face is selected with `SelectByID2` at the point (not
  `Select4`, which carries no point) and the tool checks the picked face passes
  through it. Names resolve against the installed Design Library's `forming
  tools` folder (newest SOLIDWORKS first); any `.sldftp` path also works, and
  other extensions are refused.
- **Pattern.** A linear pattern feature of the form feature builds and is
  exact (three louvers' volume), so the copy fallback was not built and the
  requirement now names one route. The direction is matched to a straight edge
  of the part; `FlipDir1` follows from the edge's start-to-end direction.

## Phase 6: Hem width (2026-11-14)

Evidence: `spikes/sheet_metal/probe_hem_width.py`; pitfall #49.

- **The stop rule's direct route does not exist:** `IHemFeatureData` has no
  offset members on SW 2025 (only `MiterGap`).
- **A split line, not a trim cut.** Before building the cut fallback, a split
  line was tried: a sketch across the edge's thin end face at each inset,
  projected with `InsertSplitLineProject` (sketch mark 4, face mark 1), splits
  the edge into three, and a hem on the middle edge is a real narrower hem.
  Q6 weighs 138.129 g (key 138.13) and flattens. A cut would have left the
  inset ends' flange shortened by the inside hem's fold, so the split line is
  the closer equivalent and the cut was not built. The spec's requirement now
  names this route.
- `inset_start_mm` is measured from the edge's end with the lower coordinate
  along it; the result's `hem_edges_mm` gives both ends so callers can check.
- **Mitre gap** is `InsertSheetMetalHem2`'s `DMiterGap`, passed at insert time.

## Phase 7: Flange profile, offsets and radius (2026-11-14)

Evidence: `spikes/sheet_metal/probe_flange_profile.py`; pitfall #50.

- **Redraw, not move.** The benchmark moved profile points after deleting the
  sketch's relations. The tool instead deletes the profile's lines and draws
  the new outline, so offsets and any polygon go through one path; offsets
  give the same volume as the benchmark's point move (5119.73 mm3). The relation
  that held the profile on its edge cannot be kept for offsets (the bottom
  points will not move while it stands), so a reshaped flange no longer
  follows its edge; the docs say so.
- **Coordinates.** Offsets and `profile_mm` are measured from the base edge's
  start (its lower end along the edge, as hem insets), read from
  `IEdgeFlangeFeatureData.Edges`, which stays the full edge after an edit.
  Flanges on several edges are refused for profile edits.
- **Failure.** A reshape that does not rebuild redraws the old lines; a
  refused length or relief also puts the old outline back; a radius that does
  not rebuild restores the old radius and allowance.
- `set_bend_radius` covers edge flanges (the benchmark's C3001 case); the part's
  default radius is unchanged and reported.

## Phase 8: Gauge table on an existing part, flat check (2026-11-14)

Evidence: `spikes/sheet_metal/probe_gauge_flat.py`; pitfall #51.

- **Gauge.** `IBaseFlangeFeatureData` takes the table after the part is built;
  the bends keep their K, so the table's K is set on each (as
  `set_sheet_metal_bend_parameters`). A failed change puts the Base-Flange's
  old values back.
- **Excel fallback.** Detected as no body or K -1 after the change. The table
  is read without SOLIDWORKS: `.xlsx` with the standard library (zip + XML,
  parsed with `defusedxml`), `.xls` with `xlrd` (a project dependency since
  phase 8, imported only then). This machine has no `.xls` gauge table and a
  working Excel, so the fallback route is unit-tested, not live-tested; the
  reader was checked on SOLIDWORKS' aluminium sample saved as `.xls` by Excel
  (Gauge 14: 2 mm, radii 2-10, K 0.5). Only K-factor gauge tables (the `Gauge No.`
  layout) are read this way.
- **Overlap.** SOLIDWORKS does not report it; the check tests the largest flat
  face's outline for proper self-crossings (curves tessellated) and names the
  features beside the crossing edges, leaving out the Flat-Pattern itself.

