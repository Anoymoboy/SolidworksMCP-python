# Tasks

Each phase is its own branch and PR: probe, build, unit tests, live tests,
live demo sign-off, merge. A phase starts only after the previous one merged.

## 1. Bend calculation and gauge tables (Bend Allowance, Bend Deduction, Gauge Tables, Bending calculation options)

- [x] 1.1 Probe `spikes/sheet_metal/probe_bend_calculation.py` (rounds 2 and 3 in `_2`/`_3`): set BA, BD, K-factor and a bend table through `ICustomBendAllowance`; set a sample gauge table and gauge; verify the L-bracket flat lengths 76.5 mm (BD 3.5) and 75 mm (BA 3.0). Found: editing needs every bend sub-feature; flanges must get the part's allowance; findings in pitfall #36
- [x] 1.2 Adapter + layers: `create_base_flange` options, `set_sheet_metal_bend_parameters`, richer `get_sheet_metal_parameters`, flanges/hems/miters on the part's calculation; fake-COM, mock and pass-through tests
- [x] 1.3 Tools, support levels, hints, docs, skill, progress
- [ ] 1.4 Live tests for the bend calculation scenarios (passing on SW 2025: K/BA/BD flat lengths, bend table, change then flange, gauge table); demo and merge

## 2. Closed corner, jog, sketched bend

- [ ] 2.1 Probes for `InsertSheetMetalClosedCorner`, `InsertSheetMetalJog`, `InsertSheetMetal3dBend`: selection marks, enum values, feature data
- [ ] 2.2 `add_closed_corner`, `add_jog`, `add_sketched_bend` through every adapter layer, with clean-up on failure; unit tests
- [ ] 2.3 Tools, docs and the rest
- [ ] 2.4 Live tests: box corner volume, 10 mm jog step, plate bent in two; demo and merge

## 3. Unfold / Fold and curved edge flange

- [ ] 3.1 Probes: unfold one bend, cut across it, fold; edge flange on an arc edge
- [ ] 3.2 `add_unfold`, `add_fold`; curved edges in `add_edge_flange`; unit tests
- [ ] 3.3 Tools, docs and the rest
- [ ] 3.4 Live tests for both scenarios; demo and merge

## 4. Convert to sheet metal

- [ ] 4.1 Probe up to three routes for `InsertConvertToSheetMetal2` (stop rule in design.md); record results
- [ ] 4.2 `convert_to_sheet_metal` (or `not_supported` with the reason if no route builds); unit tests
- [ ] 4.3 Live test: shelled box, four bends, flat area; demo and merge

## 5. Forming tools

- [ ] 5.1 Probe `InsertFormToolFeature` with the Design Library louver; locate the library from the install
- [ ] 5.2 `insert_forming_tool`; unit tests
- [ ] 5.3 Live test: louver on a plate, still flattens; demo and merge

## 6. Hem width and hem improvements

- [ ] 6.1 Probe the two remaining direct routes for hem insets (stop rule in design.md), then the trim-cut fallback
- [ ] 6.2 `inset_start_mm`, `inset_end_mm`, `miter_gap_mm` on `add_hem`; unit tests
- [ ] 6.3 Live test: sheet metal benchmark Q6 at 138.13 g within 0.05 g; demo and merge

## 7. Close-out

- [ ] 7.1 Re-run the 18-topic check: every topic backed by a passing live test; update the coverage table
- [ ] 7.2 Archive this change and sync `openspec/specs/tools/sheet-metal/spec.md` (and archive `add-multi-edge-flange` first, which is still open)
