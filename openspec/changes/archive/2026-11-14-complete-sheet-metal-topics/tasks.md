# Tasks

Each phase is its own branch and PR: probe, build, unit tests, live tests,
live demo sign-off, merge. A phase starts only after the previous one merged.
Probe results from the 2026-11-11 sheet metal benchmark run are in
`benchmark-findings.md`, with the scripts that proved them in
`spikes/sheet_metal/benchmark/`; a probe task those results settle is checked off
and cites them.

## 1. Bend calculation and gauge tables (Bend Allowance, Bend Deduction, Gauge Tables, Bending calculation options)

- [x] 1.1 Probe `spikes/sheet_metal/probe_bend_calculation.py` (rounds 2 and 3 in `_2`/`_3`): set BA, BD, K-factor and a bend table through `ICustomBendAllowance`; set a sample gauge table and gauge; verify the L-bracket flat lengths 76.5 mm (BD 3.5) and 75 mm (BA 3.0). Found: editing needs every bend sub-feature; flanges must get the part's allowance; findings in pitfall #36
- [x] 1.2 Adapter + layers: `create_base_flange` options, `set_sheet_metal_bend_parameters`, richer `get_sheet_metal_parameters`, flanges/hems/miters on the part's calculation; fake-COM, mock and pass-through tests
- [x] 1.3 Tools, support levels, hints, docs, skill, progress
- [x] 1.4 Live tests for the bend calculation scenarios (passing on SW 2025: K/BA/BD flat lengths, bend table, change then flange, gauge table); demo and merge

## 2. Closed corner, jog, sketched bend

- [x] 2.1a Closed corner probe, settled by the benchmark (A2001, A5002; `closed_corner.py`, `edit_corner.py`): select the flange end faces with `IEntity.Select4`, `IModelDoc2.InsertSheetMetalClosedCorner()`, then `IClosedCornerFeatureData` (`CornerType` 1/2/3, `GapDistance`, `OverlapUnderlapRatio`, `OpenBendRegion`) through `ModifyDefinition`; needs separate flanges, not a one-feature mitred edge flange
- [x] 2.1b Sketched bend probe (`probe_corner_jog_bend.py`): sketch selected as "SKETCH", fixed face by `SelectByID2` at a point, `FeatureManager.InsertSheetMetal3dBend(angle, True, r, False, 1, null_callout)` builds `SM3dBend`
- [x] 2.1c Jog: `InsertSheetMetalJog` built nothing in ~150 combinations; the user chose (2026-11-12) to build `add_jog` as two sketched bends. Probed: positions 0-3 = centreline / material inside / material outside / bend outside; far bend first, flipped; 10 mm outside jogs at 90° and 45° measured 10.000 mm (pitfall #40)
- [x] 2.2 `add_closed_corner`, `add_jog`, `add_sketched_bend` in the real adapter (`sheet_metal_features.py`), base, circuit breaker and pool, with clean-up on failure (every `AccessSelections` released in a `finally`); fake-COM and pass-through tests
- [x] 2.2m Mock adapter mirrors the three tools; mock tests
- [x] 2.3 Tools, support levels, hints, catalog, skill, coverage, pitfalls #39-#40, progress
- [x] 2.4 Live tests, 8 passing on SW 2025 (`tests/live/test_live_sw_sheet_metal_features.py`: underlap/overlap corner face positions, corner errors, plate bent in two, 10 mm jogs at 90°/45°/flipped, too-low jog); demoed and merged (PR #9)

## 3. Unfold / Fold and curved edge flange

- [x] 3.1 Probes: unfold one bend, cut across it, fold (fixed face mark 1, bend features mark 0); edge flange on an arc edge: no route builds one (edge, miter, swept flange tried; pitfall #46)
- [x] 3.2 `add_unfold`, `add_fold`; curved edges stay refused in `add_edge_flange`, with the reason; unit tests
- [x] 3.3 Tools, docs and the rest
- [x] 3.4 Live tests passing on SW 2025: unfold (146.712 mm flat), cut 1000 mm3 across the bend, fold back to 100 x 50 x 60; refusals; a curved edge refused with the reason. Demoed (GIFs) and merged

## 4. Convert to sheet metal

- [x] 4.1 Route settled by the benchmark (B1001-B3001, `convert_sm.py`): `InsertConvertToSheetMetal2` with the fixed face at mark 0, bend edges at mark 1 and no rip edges selected (SW finds them; selecting any makes it fail); it returns False even when it builds, so success is judged by the Sheet-Metal feature and body; rip corners default to open butt
- [x] 4.2 `convert_to_sheet_metal` through the adapter layers (`sheet_metal_convert.py`); corner types probed: 0 open butt, 1 overlap, 2 underlap (`probe_convert.py`, pitfall #47); unit tests
- [x] 4.2m Mock adapter mirror; mock tests
- [x] 4.3 Live tests passing on SW 2025 (`test_live_sw_sheet_metal_convert.py`): shelled box, four bends, flat 175.068 x 135.068 mm as calculated; overlap/underlap corners; refusals leave the part unchanged; demoed (GIFs) and merged

## 5. Forming tools

- [x] 5.1 Call settled by the benchmark (D1001, D2001, `place_louver.py`): select the target face at the tool's centre point with `SelectByID2`, then `IFeatureManager.InsertFormToolFeature(path, flip, rotation_rad, "", False, True, True, True, False)`; the `.SLDFTP` path can be anywhere, no Design Library copy needed
- [x] 5.2 `insert_forming_tool` through the adapter layers (`sheet_metal_forming.py`): Design Library names or `.sldftp` paths; the face picked with `SelectByID2` so the centre counts (pitfall #48); unit tests
- [x] 5.2m Mock adapter mirror for `insert_forming_tool` and `pattern_forming_tool`; mock tests
- [x] 5.3 `pattern_forming_tool`: the linear pattern feature builds (form feature mark 4, a straight edge mark 1; `probe_forming.py`), so no copy fallback is needed; unit tests
- [x] 5.4 Live tests passing on SW 2025 (`test_live_sw_sheet_metal_forming.py`): louver on a plate (+213.81 mm3, one body, still flattens); a 1x3 row toward -x adds two louvers' volume, copies 30 and 60 mm along; refusals; demoed (GIFs) and merged

## 6. Hem width and hem improvements

- [x] 6.1 Probed (`probe_hem_width.py`): `IHemFeatureData` has no offsets, so the stop rule's direct route does not exist; a split line on the edge's end face at each inset (sketch mark 4, face mark 1) splits the edge, and the hem on the middle edge is exact (Q6 138.129 g), so the trim-cut fallback was not needed (pitfall #49). The benchmark ruled out editing the hem's profile sketch: moving its line fails while the on-edge relation exists, and without it the hem does not rebuild (B3001, `benchmark-findings.md`)
- [x] 6.2 `inset_start_mm`, `inset_end_mm`, `miter_gap_mm` on `add_hem` through the adapter layers (`sheet_metal_hems.py`; the mitre gap is `InsertSheetMetalHem2`'s `DMiterGap`); unit tests
- [x] 6.3 Live tests passing on SW 2025 (`test_live_sw_sheet_metal_hems.py`): sheet metal benchmark Q6 at 138.129 g (key 138.13), still flattens; a 1 mm mitre gap (1008.31 mm3 against 1018.49); refusals; demoed (GIFs) and merged

## 7. Edge flange profile, offsets and bend radius

- [x] 7.1 Probe with `flange_probe.py`, `edit_flange.py`, `move_profile_points.py`: rewrite an edge flange's profile sketch (delete its relations, move points under `SetAddToDB`), set length, set a custom relief through `IEdgeFlangeFeatureData`; and `UseDefaultBendRadius`/`BendRadius`/custom allowance on one flange. Done in `probe_flange_profile.py`: the bottom points only move once the edge relation goes; redrawing the lines works; the base edge and length stay readable (pitfall #50)
- [x] 7.2 `add_edge_flange` `start_offset_mm`/`end_offset_mm`; `edit_flange_profile` (start/end offsets, length, polygon profile, custom relief type and size); `set_bend_radius` on one flange (radius and its own bend allowance); every layer but the mock, clean-up; unit tests (`sheet_metal_flange_edits.py`, 100%)
- [x] 7.2m Mock adapter mirror for the three; mock tests
- [x] 7.3 Tools, docs and the rest
- [x] 7.4 Live tests passing on SW 2025 (`test_live_sw_sheet_metal_flange_edits.py`): offset flange 70 mm wide (5119.73 mm3), trapezoid and five-sided outlines, offsets + length + rectangular and obround relief on an existing flange, R5 K 0.5 flattens to the hand calculation 95.4248 mm; refusals; demoed (GIFs) and merged

## 8. Gauge table on an existing part, flat pattern check

- [x] 8.1 Probe with `apply_gauge.py`: `IBaseFlangeFeatureData` `UseGaugeTable`, `GaugeTablePath`, `ThicknessTableName`, `TableRadius` on the part's base flange; detect the Excel-licence failure (K becomes -1, no body) and the `xlrd` fallback; probe the flat self-overlap check (flat body faces projected to the flat plane, pairwise outline intersection) on a part whose flanges overlap. Done in `probe_gauge_flat.py` (pitfall #51); no `.xls` table or broken Excel here, so the Excel fallback is unit-tested only
- [x] 8.2 `apply_gauge_table` (gauge table and gauge on an existing part; when SolidWorks cannot read the table's values, read it without Excel and set thickness, radius and bend values directly, and say so); adds `xlrd` to the project dependencies for `.xls` tables (approved 2026-11-14); unit tests
- [x] 8.3 `check_flat_pattern`: flat extents per axis and whether the flat outline overlaps itself; unit tests
- [x] 8.3m Mock adapter mirror for `apply_gauge_table` and `check_flat_pattern`; mock tests
- [x] 8.4 Tools, docs, live tests passing on SW 2025 (`test_live_sw_sheet_metal_gauge_flat.py`): Gauge 14 on a 3 mm bracket gives 2 mm, R2, K 0.5 and the hand-calculated blank; an unknown gauge or radius is refused; the notched plate's overlap is reported with both flanges named; a plain flat is not; demoed (GIFs) and merged

## 9. Close-out

- [x] 9.1 Re-run the 18-topic check: every topic backed by a passing live test; update the coverage table. All 59 sheet metal live tests pass on SW 2025 (one per process); 17 of 18 topics covered, curved edge flange refused with the reason (pitfall #46); table in the sheet metal catalog. The check found `export_flat_pattern` failing on a part never saved (the DXF test only used a saved sample, not installed here): fixed by passing the document title, with a live test on a part the tools build
- [x] 9.2 Archive this change and sync `openspec/specs/tools/sheet-metal/spec.md` (and archive `add-multi-edge-flange` first, which is still open)
