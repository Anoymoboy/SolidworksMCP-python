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

- **Convert to Sheet Metal** returned False before. The probe tries the
  selection marks from the API help example and the `Get/SetBendEdges` route
  through feature data. Stop rule: three documented routes; if none builds,
  the tool ships `not_supported` with the reason and the topic stays ❌.
- **Hem width.** Five routes failed. Remaining: edit the hem's internal edge
  sketch after creation, and `IHemFeatureData` offsets through
  `ModifyDefinition` on a rebuilt part. Stop rule: two more routes; then the
  fallback route (full-width hem, then a through cut of the inset ends, folded
  state) is used and must reproduce Q6's 138.13 g.
- **Forming tools** need a forming tool part. The Design Library path is read
  from the SOLIDWORKS install (`ntpath`, as the simulation material library
  does) and is never written to.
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
